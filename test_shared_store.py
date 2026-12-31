import os
import unittest
import tempfile
from unittest.mock import patch
import test_public_release as base
from public_smem.shared_store import SharedMemory, SnapshotClient, OriginGuard
from public_smem.intelligence import Book, Details
from cryptography.exceptions import InvalidTag


class FakeStore:
    url="https://edge.example"
    token="f"*48
    def __init__(self):
        self.rows={}
        self.calls=[]
    def admit(self, key):
        self.calls.append(key)
    def get(self,key):
        return self.rows.get(key,(0,b""))
    def put(self,key,version,data):
        if self.get(key)[0]!=version:
            raise ValueError("Concurrent update")
        self.rows[key]=(version+1,data)


class SharedTests(unittest.TestCase):
    def setUp(self):
        self.remote=FakeStore()
        self.primary=SharedMemory("https://issuer.example/","ab"*32,self.remote)
        self.secondary=SharedMemory("https://issuer.example/","ab"*32,self.remote)

    def save(self,store,user,text):
        with store.open(user) as m, m._conn:
            return Book(m,"demo").save(text,"fact",Details())["id"]

    def read(self,store,user):
        with store.open(user,read_only=True) as m:
            return m.list_namespace("demo")["memories"]

    def test_bidirectional_and_isolated(self):
        mid=self.save(self.primary,"alice","Orange record")
        self.assertEqual(self.read(self.secondary,"alice")[0]["id"],mid)
        self.assertEqual(self.read(self.secondary,"bob"),[])
        self.save(self.secondary,"alice","Second record")
        self.assertEqual(len(self.read(self.primary,"alice")),2)
        self.assertEqual(len(self.remote.rows),1)
        self.assertNotIn(b"Orange record",next(iter(self.remote.rows.values()))[1])

    def test_simultaneous_writers_do_not_overwrite(self):
        with self.assertRaisesRegex(ValueError,"Concurrent update"):
            with self.primary.open("a") as m, m._conn:
                Book(m,"demo").save("Stale write","fact",Details())
                mid=self.save(self.secondary,"a","Winner")
        self.assertEqual([x["id"] for x in self.read(self.primary,"a")],[mid])

    def test_no_write_on_error(self):
        with self.assertRaises(RuntimeError):
            with self.primary.open("a"):
                raise RuntimeError()
        self.assertFalse(self.remote.rows)

    def test_no_local_fallback_on_corruption_or_unavailability(self):
        self.save(self.primary,"a","original")
        key=next(iter(self.remote.rows))
        version,data=self.remote.rows[key]
        self.remote.rows[key]=(version+1,data)
        with self.assertRaises(InvalidTag):
            self.read(self.secondary,"a")
        self.remote.get=lambda k: (_ for _ in ()).throw(RuntimeError("Unavailable"))
        with self.assertRaises(RuntimeError):
            self.read(self.secondary,"a")

    def test_protocol_requires_secure_endpoint(self):
        for url in ("http://example.org","https://usr:pass@example.org","https://example.org/foo"):
            with self.assertRaises(ValueError):
                SnapshotClient(url,"t"*48)

    def test_origin_and_oauth_are_both_required(self):
        async def inner(scope,receive,send):
            self.assertEqual(dict(scope["headers"])[b"host"],b"edge.example")
            self.assertNotIn(b"x-smem-origin",dict(scope["headers"]))
            from starlette.responses import Response
            await Response(status_code=401)(scope,receive,send)
        guard=OriginGuard(inner,self.primary,"https://edge.example/mcp","a"*48)
        c=base.TestClient(guard)
        self.assertEqual(c.get("/mcp").status_code,403)
        headers={"x-smem-origin":"a"*48}
        self.assertEqual(c.get("/mcp",headers=headers).status_code,401)
        self.assertEqual(c.get("/ready/shared",headers=headers).headers["x-smem-store"],guard.store_id)


class BackupDrill(unittest.TestCase):
    def test_recover_and_seed_without_overwrite(self):
        from pathlib import Path
        from cryptography.fernet import Fernet, InvalidToken
        from public_smem.snapshot_admin import export, restore, import_verified
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            source=base.PublicMemory(root/"source","https://issuer.example/","ab"*32)
            with source.open("alice") as m, m._conn:
                mid=Book(m,"demo").save("Recover me","fact",Details())["id"]
            key=Fernet.generate_key()
            archive=root/"archive"
            counts=export(source.root,archive,key)
            self.assertEqual(counts,{"databases":1,"records":1})
            with self.assertRaises(ValueError):
                restore(archive,source.root,key)
            with self.assertRaises(InvalidToken):
                restore(archive,root/"bad",Fernet.generate_key())
            self.assertFalse((root/"bad").exists())
            remote=FakeStore()
            store=SharedMemory(source.issuer,source.master.hex(),remote)
            for _ in range(2):
                self.assertEqual(import_verified(archive,key,store),counts)
            with store.open("alice",read_only=True) as m:
                self.assertEqual(m.list_namespace("demo")["memories"][0]["id"],mid)
            with store.open("alice") as m, m._conn:
                Book(m,"demo").save("New record","fact",Details())
            with self.assertRaises(RuntimeError):
                import_verified(archive,key,store)
            next(archive.glob("*.sqlite3.enc")).write_bytes(b"broken")
            with self.assertRaises(InvalidToken):
                restore(archive,root/"bad",key)
            self.assertFalse((root/"bad").exists())


class DualOriginMCP(unittest.TestCase):
    def test_one_token_two_backends_with_shared_memory_and_scopes(self):
        from contextlib import ExitStack
        import json
        fixture=base.PublicTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        remote=FakeStore()
        with ExitStack() as stack:
            clients=[]
            for _ in range(2):
                s=SharedMemory(fixture.issuer, "ab"*32, remote)
                # Shared storage owns quota admission; local settings must not
                # create a second conflicting budget.
                with patch.dict(os.environ,{"SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE":"1",
                                            "SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE":"1"}):
                    mcp=base.create_app(fixture.issuer,fixture.resource,"review-client",s,fixture.verifier)
                clients.append(stack.enter_context(base.TestClient(
                    base.make_http_app(mcp),base_url="https://testserver")))
            def run(idx,name,args,token):
                r=clients[idx].post("/mcp",headers={"Accept":"application/json, text/event-stream",
                   "Authorization":"Bearer "+token},json={"jsonrpc":"2.0","method":"tools/call",
                   "id":1,"params":{"name":name,"arguments":args}})
                self.assertEqual(r.status_code,200)
                result=r.json()["result"]
                if result.get("isError"):
                    return result
                return result.get("structuredContent") or json.loads(result["content"][0]["text"])
            token=fixture.token()
            saved=run(0,"memory_remember",{"text":"Blue"},token)
            self.assertEqual(run(1,"memory_list",{},token)["memories"][0]["id"],saved["id"])
            changed=run(1,"memory_update",{"id":saved["id"],"text":"Green"},token)
            self.assertEqual(run(0,"memory_list",{},token)["memories"][0]["id"],changed["id"])
            self.assertEqual(run(1,"memory_list",{},fixture.token("bob"))["total"],0)
            self.assertTrue(run(1,"memory_remember",{"text":"forbidden"},
                                fixture.token(scope="memory:read"))["isError"])
            self.assertEqual(len(set(remote.calls)),2)
            # Shared mode uses the remote quota once per call, not a second
            # local process bucket; changing origins does not refresh it.
            from public_smem.public_server import PublicRateLimiter
            limiter=PublicRateLimiter(12,120,subject_burst=40,clock=lambda:100.0)
            remote.admit=limiter.consume
            with patch.dict(os.environ,{"SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE":"1"}):
                for idx in range(26):
                    result=run(idx%2,"memory_list",{},token)
                    self.assertFalse(result.get("isError"))
                for idx in range(14):
                    self.assertFalse(run(idx%2,"memory_list",{},token).get("isError"))
                self.assertTrue(run(0,"memory_list",{},token)["isError"])
