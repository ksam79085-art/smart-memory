"""Offline regression tests: generated JWTs and fake inference only."""
import importlib.util
import os
import pathlib
import tempfile
import time
import types
import unittest
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

ROOT=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("public_smem",ROOT/"__init__.py",submodule_search_locations=[str(ROOT)])
mod=importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name]=mod
spec.loader.exec_module(mod)
from public_smem.public_auth import PublicVerifier
from public_smem.public_memory import PublicMemory
from public_smem.public_server import create_app, make_http_app
from public_smem.hybrid_router import HybridRouter, Provider

class PublicTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        self.issuer="https://issuer.example/"
        self.resource="https://testserver/mcp"
        key=self.key
        class TestJWKS:
            def get_signing_key_from_jwt(self,t): return types.SimpleNamespace(key=key.public_key())
        self.verifier=PublicVerifier(self.issuer,self.resource,"review-client",TestJWKS())
        self.store=PublicMemory(self.tmp.name,self.issuer,"ab"*32)
        self.cloud_calls=[]
        def cloud(s,p,t): self.cloud_calls.append((s,p)); return "Cloud stub"
        self.router=HybridRouter([Provider("local-test",True,lambda s,p,t:"Local stub"),Provider("cloud-test",False,cloud)],True)
        app=create_app(self.issuer,self.resource,"review-client",self.store,self.router,self.verifier)
        self.client=TestClient(make_http_app(app),base_url="https://testserver")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)
    def token(self,sub="alice",scope="memory:read memory:write memory:delete",**kw):
        now=int(time.time())
        return jwt.encode(dict(iss=self.issuer,aud=self.resource,sub=sub,iat=now,exp=now+120,
                               azp="review-client",scope=scope,**{})|kw,self.key,algorithm="RS256")
    def rpc(self,method,params=None,token=None):
        headers={"Accept":"application/json, text/event-stream"}
        if token: headers["Authorization"]="Bearer "+token
        return self.client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":method,"params":params or {}},headers=headers)
    def call(self,name,args=None,token=True):
        r=self.rpc("tools/call",{"name":name,"arguments":args or {}},self.token() if token is True else token)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()["result"]
    def ok(self,name,args=None,token=True):
        r=self.call(name,args,token)
        self.assertFalse(r.get("isError"),r)
        return r.get("structuredContent") or __import__("json").loads(r["content"][0]["text"])
    def test_auth_required(self):
        self.assertEqual(self.rpc("tools/list").status_code,401)
    def test_metadata(self):
        d=self.client.get("/.well-known/oauth-protected-resource/mcp").json()
        self.assertEqual(d["resource"],self.resource)
        self.assertEqual(set(d["scopes_supported"]),{"memory:read","memory:write","memory:delete"})
    def test_bad_audience(self):
        self.assertEqual(self.rpc("tools/list",token=self.token(aud="https://other.example")).status_code,401)
    def test_bad_client(self):
        self.assertEqual(self.rpc("tools/list",token=self.token(azp="other")).status_code,401)
    def test_machine_token(self):
        self.assertEqual(self.rpc("tools/list",token=self.token(gty="client-credentials")).status_code,401)
    def test_expired(self):
        self.assertEqual(self.rpc("tools/list",token=self.token(exp=1)).status_code,401)
    def test_tools_and_metadata(self):
        r=self.rpc("tools/list",token=self.token()).json()["result"]["tools"]
        self.assertEqual(len(r),7)
        for x in r:
            for k in ("readOnlyHint","destructiveHint","openWorldHint"):
                self.assertIsInstance(x["annotations"][k],bool)
    def test_readonly(self):
        r=self.call("memory_remember",{"text":"sample"},self.token(scope="memory:read"))
        self.assertTrue(r["isError"])
    def test_memory_isolation(self):
        mid=self.ok("memory_remember",{"text":"Alice blue"})["id"]
        bob=self.token(sub="bob")
        self.assertEqual(self.ok("memory_list",token=bob)["memories"],[])
        self.assertEqual(self.ok("memory_history",{"id":mid},bob)["history"],[])
        self.assertEqual(self.ok("memory_delete",{"id":mid},bob)["deleted"],False)
        self.assertTrue(self.call("memory_update",{"id":mid,"text":"change"},bob)["isError"])
        self.assertEqual(len(list(pathlib.Path(self.tmp.name).glob("*.sqlite3"))),2)
        with self.store.open("alice") as a:
            enc=a._conn.execute("SELECT content FROM memories").fetchone()[0]
        self.assertNotIn("Alice blue",enc)
        with self.store.open("bob") as b:
            with self.assertRaises(Exception): b.crypto.decrypt(enc)
    def test_chain_delete(self):
        old=self.ok("memory_remember",{"text":"blue"})["id"]
        new=self.ok("memory_update",{"id":old,"text":"green"})["id"]
        self.assertEqual(len(self.ok("memory_history",{"id":new})["history"]),2)
        self.assertTrue(self.ok("memory_delete",{"id":old})["deleted"])
        self.assertEqual(self.ok("memory_history",{"id":new})["history"],[])
    def test_private_router(self):
        r=self.ok("brain_query",{"message":"Design a plan","allow_cloud":True})
        self.assertEqual(r["provider"],"local-test")
        self.assertEqual(self.cloud_calls,[])
    def test_cloud_scope_and_no_memory(self):
        self.ok("memory_remember",{"text":"private zebra"})
        t=self.token(scope="memory:read memory:write memory:delete model:cloud")
        r=self.ok("brain_query",{"message":"Design a plan","privacy":"public","allow_cloud":True},t)
        self.assertEqual(r["provider"],"cloud-test")
        self.assertNotIn("private zebra",str(self.cloud_calls))
    def test_invalid_ns(self):
        self.assertTrue(self.call("memory_list",{"ns":"../other"})["isError"])
    def test_legacy_not_mounted(self):
        r=self.client.post("/mcp/old-secret",json={})
        self.assertEqual(r.status_code,404)

if __name__=="__main__": unittest.main()
