"""Integration suite: disposable PostgreSQL, two origins, signed synthetic JWTs."""
import os
import pathlib
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import psycopg
from starlette.testclient import TestClient
import test_public_release as base
import test_mcp_surface as smoke
from public_smem.postgres_store import PostgresSnapshots, binding_for, postgres_memory, PostgresOriginGuard
from public_smem.public_server import create_app,make_http_app

ADMIN=os.environ.get("SMEM_TEST_PG_ADMIN","")
RUNTIME=os.environ.get("SMEM_TEST_PG_RUNTIME","")
ISSUER="https://issuer.example/"
MASTER="ab"*32
STORE_ID="e82ac980-8589-4ca1-9766-0047542c7994"

@unittest.skipUnless(ADMIN and RUNTIME,"Disposable PostgreSQL fixture required")
class PostgresIntegration(unittest.TestCase):
    token,rpc,call,ok=(
        getattr(base.PublicTests,n) for n in ("token","rpc","call","ok"))
    @classmethod
    def setUpClass(cls):
        # Refuse a non-loopback DSN before any schema operation.
        for dsn in (ADMIN,RUNTIME):
            opts=psycopg.conninfo.conninfo_to_dict(dsn)
            if opts.get("host") not in ("localhost","127.0.0.1") or opts.get("dbname")!="smem_ci" or opts.get("sslmode")!="disable":
                raise RuntimeError("Refuse non-disposable database")
        with psycopg.connect(ADMIN,autocommit=True) as db:
            db.execute(pathlib.Path(__file__).with_name("supabase_schema.sql").read_text())
            db.execute("CREATE ROLE smem_ci_runtime LOGIN PASSWORD 'synthetic-only'")
            db.execute("GRANT smem_runtime TO smem_ci_runtime")
        PostgresSnapshots(ADMIN,binding_for(ISSUER,MASTER,STORE_ID),allow_local_test=True,initialize=True)

    def setUp(self):
        with psycopg.connect(ADMIN) as db:
            db.execute("TRUNCATE smem_shared.snapshots,smem_shared.subject_rate")
            db.execute("UPDATE smem_shared.control SET global_tokens=120, rate_at=extract(epoch from clock_timestamp()),snapshot_count=0,total_bytes=0")
        base.PublicTests.setUp(self)
        self.left=postgres_memory(self.issuer,MASTER,STORE_ID,RUNTIME,allow_local_test=True)
        self.right=postgres_memory(self.issuer,MASTER,STORE_ID,RUNTIME,allow_local_test=True)
        self.client=TestClient(make_http_app(create_app(self.issuer,self.resource,"review-client",
                            self.left,self.verifier)),base_url="https://testserver")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)
        self.other=TestClient(make_http_app(create_app(self.issuer,self.resource,"review-client",
                            self.right,self.verifier)),base_url="https://testserver")
        self.other.__enter__()
        self.addCleanup(self.other.__exit__,None,None,None)

    def test_gateway_guard_binding_and_database_failure(self):
        token="g"*48
        app=PostgresOriginGuard(make_http_app(create_app(self.issuer,self.resource,"review-client",
                            self.left,self.verifier)),self.left,self.resource,token)
        with TestClient(app,base_url="https://provider.example") as client:
            self.assertEqual(client.get("/ready/shared").status_code,403)
            headers={"x-smem-origin":token}
            ready=client.get("/ready/shared",headers=headers)
            self.assertEqual(ready.status_code,200)
            self.assertEqual(ready.headers["X-SMEM-Store"],self.left.remote.binding)
            self.assertEqual(client.post("/mcp",json={}).status_code,403)
            with patch.object(self.left.remote,"check_ready",side_effect=RuntimeError("unavailable")):
                failed=client.get("/ready/shared",headers=headers)
                self.assertEqual(failed.status_code,503)
                self.assertNotIn("X-SMEM-Store",failed.headers)
    def test_two_origins_share_update_history_delete_and_isolation(self):
        a=self.token(sub="alice")
        mid=self.ok("memory_remember",{"text":"synthetic blue","ns":"demo"},a)["id"]
        first=self.client
        self.client=self.other
        self.assertEqual(self.ok("memory_list",{"ns":"demo"},a)["memories"][0]["id"],mid)
        self.assertEqual(self.ok("memory_list",{"ns":"demo"},self.token(sub="bob"))["total"],0)
        change=self.ok("memory_update",{"id":mid,"text":"synthetic green","ns":"demo"},a)["id"]
        self.client=first
        self.assertEqual(len(self.ok("memory_history",{"id":change,"ns":"demo"},a)["history"]),2)
        self.assertTrue(self.call("memory_remember",{"text":"denied"},self.token(sub="alice",scope="memory:read"))["isError"])
        self.assertEqual(self.rpc("tools/list",token=self.token(azp="other")).status_code,401)
        self.assertEqual(self.rpc("tools/list",token=self.token(aud="https://wrong.example")).status_code,401)
        self.client=self.other
        prev=self.ok("memory_delete",{"id":change,"ns":"demo","preview":True},a)
        self.assertTrue(self.ok("memory_delete",{"id":change,"ns":"demo","expected_current_id":prev["current_id"]},a)["deleted"])
        self.client=first
        self.assertEqual(self.ok("memory_list",{"ns":"demo"},a)["total"],0)
        self.assertEqual(self.ok("memory_history",{"id":change,"ns":"demo"},a)["history"],[])

    def test_pending_conflict_and_cache_cross_origin(self):
        ns="queue-shared"
        a=self.token(sub="conflict-a")
        original=self.ok("memory_remember",{"ns":ns,"text":"Budget 100","details":{"key":"budget"}},a)
        self.assertEqual(self.ok("project_resume",{"ns":ns},a)["pending_conflicts"]["count"],0)
        self.assertEqual(self.ok("project_resume",{"ns":ns},a)["pending_conflicts"]["count"],0)
        left=self.client
        self.client=self.other
        proposed=self.ok("memory_remember",{"ns":ns,"text":"Budget 200","details":{"key":"budget"}},a)
        self.assertFalse(proposed["written"])
        cid=proposed["conflict_id"]
        self.client=left
        view=self.ok("project_resume",{"ns":ns},a)
        self.assertEqual(view["pending_conflicts"]["count"],1)
        self.assertEqual(view["pending_conflicts"]["items"][0]["id"],cid)
        self.assertEqual(self.ok("project_resume",{"ns":ns},self.token(sub="conflict-b"))["pending_conflicts"]["count"],0)
        self.client=self.other
        resolved=self.ok("memory_update",{"ns":ns,"id":original["id"],"conflict_id":cid,"conflict_resolution":"replace"},a)
        self.assertEqual(resolved["version"],2)
        self.client=left
        self.assertEqual(self.ok("project_resume",{"ns":ns},a)["pending_conflicts"]["count"],0)
        self.assertEqual(self.ok("memory_search",{"ns":ns,"query":"Budget 200"},a)["memories"][0]["id"],resolved["id"])
        self.assertEqual(self.ok("memory_history",{"ns":ns,"id":resolved["id"]},a)["total"],2)

    def test_all_26_tools_actual_shared_postgres(self):
        self.assertEqual(len(smoke.MCPSurfaceSmoke.exercise(self,"full-surface")),26)

    def test_cas_and_ciphertext_binding(self):
        ident=self.left._digest("database","fixture")
        # Encrypted bytes are opaque to the transport. Race two writes at v0.
        data1=self.left.encode(ident,1,b"synthetic one")
        data2=self.right.encode(ident,1,b"synthetic two")
        def write(remote,data):
            try: remote.put(ident,0,data); return True
            except ValueError: return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(write,self.left.remote,data1)
            b=pool.submit(write,self.right.remote,data2)
            self.assertEqual(sum([a.result(),b.result()]),1)
        version,enc=self.left.remote.get(ident)
        self.assertEqual(version,1)
        self.assertIn(self.right.decode(ident,version,enc),(b"synthetic one",b"synthetic two"))
        self.assertNotIn(b"synthetic",enc)
        with self.assertRaises(RuntimeError):
            postgres_memory(ISSUER,"cd"*32,STORE_ID,RUNTIME,allow_local_test=True)
        with self.assertRaises(RuntimeError):
            postgres_memory("https://other.example/",MASTER,STORE_ID,RUNTIME,allow_local_test=True)
        with self.assertRaises(ValueError):
            PostgresSnapshots(RUNTIME,binding_for(ISSUER,MASTER,STORE_ID))
        with self.assertRaises(Exception):
            self.right.decode(self.right._digest("database","other"),version,enc)

    def test_shared_rate_prevents_replica_bypass(self):
        # First 40 admitted, alternating replicas; 41st is denied across both.
        ident=self.left._digest("quota","same")
        for n in range(40):
            (self.left if n%2 else self.right).remote.admit(ident)
        for remote in (self.left.remote,self.right.remote):
            with self.assertRaisesRegex(ValueError,"Shared rate limit"):
                remote.admit(ident)
        # Rate authority is independent from a different user's identity.
        self.right.remote.admit(self.right._digest("quota","another"))

    def test_runtime_lacks_ddl_or_binding_update(self):
        for q in ("CREATE TABLE smem_shared.illegal(x int)",
                  "UPDATE smem_shared.control SET binding=repeat('a',64)",
                  "DELETE FROM smem_shared.control"):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with psycopg.connect(RUNTIME) as db:
                    db.execute(q)

    def test_capacity_and_fail_closed_no_local_fallback(self):
        ident=self.left._digest("database","one")
        with psycopg.connect(ADMIN) as db:
            db.execute("UPDATE smem_shared.control SET snapshot_count=100 WHERE singleton")
        with self.assertRaisesRegex(ValueError,"capacity"):
            self.left.remote.put(ident,0,b"x"*29)
        self.assertEqual(self.right.remote.get(ident),(0,b""))
        # Missing authority must never be mistaken for a new empty database.
        with psycopg.connect(ADMIN) as db:
            db.execute("DELETE FROM smem_shared.control")
        with self.assertRaisesRegex(RuntimeError,"uninitialized"):
            self.right.remote.get(ident)
        with psycopg.connect(ADMIN) as db:
            db.execute("INSERT INTO smem_shared.control(singleton,binding,global_tokens,rate_at) VALUES(true,%s,120,extract(epoch from clock_timestamp()))",
                       (binding_for(ISSUER,MASTER,STORE_ID),))

    def test_global_budget_atomic_across_origins(self):
        with psycopg.connect(ADMIN) as db:
            db.execute("UPDATE smem_shared.control SET global_tokens=3,rate_at=extract(epoch from clock_timestamp()) WHERE singleton")
        def admit(n):
            store=self.left if n%2 else self.right
            try:
                store.remote.admit(store._digest("quota","concurrent"+str(n)))
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            accepted=list(pool.map(admit,range(10)))
        self.assertEqual(sum(accepted),3,accepted)

    def test_offline_migration_and_reverse_backup_real_postgres(self):
        import tempfile
        from pathlib import Path
        from cryptography.fernet import Fernet
        from public_smem.public_memory import PublicMemory
        from public_smem.intelligence import Book,Details
        from public_smem.snapshot_admin import export,restore,import_verified
        from public_smem.postgres_admin import export_current
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            local=PublicMemory(root/"source",ISSUER,MASTER)
            with local.open("alice") as m,m._conn:
                mid=Book(m,"demo").save("Migrated synthetic","fact",Details())["id"]
            key=Fernet.generate_key()
            archive=root/"archive"
            counts=export(local.root,archive,key)
            self.assertEqual(counts,{"databases":1,"records":1})
            for _ in range(2):
                self.assertEqual(import_verified(archive,key,self.left),counts)
            self.client=self.other
            self.assertEqual(self.ok("memory_list",{"ns":"demo"},self.token(sub="alice"))["memories"][0]["id"],mid)
            update=self.ok("memory_update",{"id":mid,"text":"Post-cutover new","ns":"demo"},self.token(sub="alice"))["id"]
            with self.assertRaises(RuntimeError):
                import_verified(archive,key,self.left)
            new_archive=root/"latest"
            self.assertEqual(export_current(self.right,new_archive,key),{"databases":1,"records":2})
            target=root/"rollback"
            self.assertEqual(restore(new_archive,target,key),{"databases":1,"records":2})
            restored=PublicMemory(target,ISSUER,MASTER)
            with restored.open("alice",read_only=True) as m:
                self.assertEqual(m.list_namespace("demo")["memories"][0]["id"],update)
