import hashlib
import json
import os
import sqlite3
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from unittest.mock import patch

from _engine import SmartMemoryEngine
from access import AccessPolicy, Principal, Unauthorized, Forbidden
from hybrid_router import HybridRouter, Provider, ProviderFailed, NoModel, _local_provider
from server import make_connector_handler, build_openapi_spec

def digest(x): return hashlib.sha256(x.encode()).hexdigest()

class HTTPIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.engine = SmartMemoryEngine(db_path=str(Path(cls.directory.name)/"test.db"),
                                      env_file="",auto_memory=True,auto_migrate=False)
        cls.engine.gemini_embed_model = "not-used"
        records = (
            (digest("owner-test-token"),Principal("o","owner",frozenset({"*"}),True)),
            (digest("editor-test-token"),Principal("e","editor",frozenset({"alpha"}))),
            (digest("viewer-test-token"),Principal("v","viewer",frozenset({"alpha"}))),
            (digest("beta-test-token"),Principal("b","owner",frozenset({"beta"}))),
        )
        cls.policy = AccessPolicy(records)
        cls.calls=[]
        def local(system, prompt, timeout):
            cls.calls.append(("local",system,prompt))
            return "local answer"
        def cloud(system, prompt, timeout):
            cls.calls.append(("cloud",system,prompt))
            return "cloud answer"
        router=HybridRouter((Provider("ollama",True,local),Provider("cloud",False,cloud)),True)
        cls.srv = ThreadingHTTPServer(("127.0.0.1",0),make_connector_handler(cls.engine,policy=cls.policy,router=router))
        cls.thread=threading.Thread(target=cls.srv.serve_forever,daemon=True);cls.thread.start()
        cls.base="http://127.0.0.1:"+str(cls.srv.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.thread.join(); cls.srv.server_close()
        cls.engine.close(); cls.directory.cleanup()

    def req(self,method,path,body=None,token="owner-test-token",extra_headers=None):
        headers={"Content-Type":"application/json"}
        if token: headers["Authorization"]="Bearer "+token
        headers.update(extra_headers or {})
        request=urllib.request.Request(self.base+path,method=method,headers=headers,
                                       data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(request,timeout=5) as response: return response.status,json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code,json.load(exc)

    def mcp(self,name,args,token="owner-test-token"):
        code,res=self.req("POST","/mcp",{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":name,"arguments":args}},token)
        if code!=200: return code,res
        return (200,json.loads(res["result"]["content"][0]["text"]),res["result"]["isError"])

    def test_auth_required_for_rest_and_mcp(self):
        with patch.dict(os.environ,{"SMEM_AUTH_REQUIRED":"false"}):
            self.assertEqual(self.req("GET","/v1/memories",token=None)[0],401)
            self.assertEqual(self.req("POST","/mcp",{"jsonrpc":"2.0","id":1,"method":"tools/list"},token=None)[0],401)

    def test_secret_mcp_path_needs_no_header(self):
        secret="s"*40
        with patch.dict(os.environ,{"SMEM_MCP_PATH_SECRET":secret}):
            handler=make_connector_handler(self.engine,policy=self.policy)
        srv=ThreadingHTTPServer(("127.0.0.1",0),handler)
        threading.Thread(target=srv.serve_forever,daemon=True).start()
        base,self.base=self.base,"http://127.0.0.1:"+str(srv.server_port)
        try:
            call={"jsonrpc":"2.0","id":1,"method":"tools/list"}
            code,d=self.req("POST","/mcp/"+secret,call,token=None)
            self.assertEqual(code,200);self.assertTrue(d["result"]["tools"])
            self.assertEqual(self.req("POST","/mcp/"+secret+"/",call,token=None)[0],200)
            for path in ("/.well-known/oauth-protected-resource","/.well-known/oauth-authorization-server/mcp",
                         "/mcp/"+secret+"/.well-known/openid-configuration"):
                self.assertEqual(self.req("GET",path,token=None)[0],404)
            for path in ("/mcp","/mcp/","/mcp/"+"x"*40):
                self.assertEqual(self.req("POST",path,call,token=None)[0],401)
            self.assertEqual(self.req("GET","/v1/namespaces",token=None)[0],401)
        finally:
            self.base=base;srv.shutdown();srv.server_close()

    def test_invalid_and_conflicting_credentials(self):
        self.assertEqual(self.req("GET","/v1/memories",token="bad")[0],401)
        self.assertEqual(self.req("GET","/v1/memories",extra_headers={"X-API-Key":"different"})[0],401)

    def test_anonymous_health_redacted(self):
        self.assertEqual(self.req("GET","/health",token=None),(200,{"status":"ok"}))

    def test_openapi_declares_query_and_auth(self):
        code,d=self.req("GET","/openapi.json",token=None)
        self.assertEqual(code,200);self.assertIn("/v1/chat",d["paths"]);self.assertIn("security",d)

    def test_owner_memory_lifecycle_over_http(self):
        code,d=self.req("POST","/v1/remember",{"text":"Orion lantern","ns":"alpha"})
        self.assertEqual(code,201)
        mid=d["id"]
        code,d=self.req("POST","/v1/search",{"query":"Orion lantern","ns":"alpha"})
        self.assertTrue(any(x["id"]==mid for x in d["results"]))
        code,d=self.req("PUT","/v1/memories/"+mid,{"text":"Orion lantern updated","ns":"alpha"})
        self.assertEqual(code,200);new=d["new_id"]
        code,d=self.req("GET","/v1/memories/"+new+"/history?ns=alpha")
        self.assertEqual(len(d["history"]),2)
        self.assertEqual(self.req("DELETE","/v1/memories/"+new+"?ns=alpha")[1],{"deleted":True})
        self.assertEqual(self.req("DELETE","/v1/memories/"+mid+"?ns=alpha")[1],{"deleted":True})

    def test_viewer_cannot_mutate(self):
        for verb,path,body in [
            ("POST","/v1/remember",{"text":"x","ns":"alpha"}),
            ("PUT","/v1/memories/abcd1234",{"text":"x","ns":"alpha"}),
            ("DELETE","/v1/memories/abcd1234?ns=alpha",None)]:
            self.assertEqual(self.req(verb,path,body,token="viewer-test-token")[0],403)

    def test_editor_can_write_not_delete(self):
        code,d=self.req("POST","/v1/remember",{"text":"editor sample","ns":"alpha"},"editor-test-token")
        self.assertEqual(code,201)
        self.assertEqual(self.req("DELETE","/v1/memories/"+d["id"]+"?ns=alpha",token="editor-test-token")[0],403)

    def test_namespace_guard(self):
        for ns in ("beta","alpha!"," alpha","default"):
            code,_=self.req("GET","/v1/memories?ns="+urllib.parse.quote(ns),token="viewer-test-token")
            self.assertIn(code,(400,403))

    def test_cross_scope_id_delete_keeps_index(self):
        mid=self.engine.save("crossscope uniquepasswordless lantern","beta")
        self.assertEqual(self.req("DELETE","/v1/memories/"+mid+"?ns=alpha",token="viewer-test-token")[0],403)
        # Owner explicitly tries an ID under wrong namespace; must not touch its FTS row.
        self.assertFalse(self.req("DELETE","/v1/memories/"+mid+"?ns=alpha")[1]["deleted"])
        self.assertTrue(any(x["id"]==mid for x in self.engine.retrieve("crossscope uniquepasswordless","beta")))
        self.assertEqual(len(self.engine.history(mid,"beta")),1)

    def test_namespace_list_filtered(self):
        self.engine.save("beta data","beta")
        code,d=self.req("GET","/v1/namespaces",token="viewer-test-token")
        self.assertTrue(all(n["ns"]=="alpha" for n in d["namespaces"]))

    def test_mcp_viewer_write_blocked(self):
        code,d,error=self.mcp("memory_remember",{"text":"no","ns":"alpha"},"viewer-test-token")
        self.assertEqual(code,200);self.assertTrue(error);self.assertEqual(d["error"],"Permission denied")

    def test_mcp_batch_enforces_each_operation(self):
        reqs=[{"jsonrpc":"2.0","id":i,"method":"tools/call","params":{"name":"memory_list","arguments":{"ns":ns}}} for i,ns in enumerate(["alpha","beta"])]
        code,res=self.req("POST","/mcp",reqs,"viewer-test-token")
        self.assertEqual(code,200)
        self.assertFalse(res[0]["result"]["isError"]);self.assertTrue(res[1]["result"]["isError"])

    def test_mcp_tools_are_filtered(self):
        code,d=self.req("POST","/mcp",{"jsonrpc":"2.0","id":1,"method":"tools/list"},"viewer-test-token")
        names={x["name"] for x in d["result"]["tools"]}
        self.assertIn("brain_query",names);self.assertNotIn("memory_delete",names)

    def test_private_query_local_and_no_automatic_memory(self):
        self.engine.save("private memory exactmarker","alpha")
        code,d=self.req("POST","/v1/chat",{"message":"private memory exactmarker","ns":"alpha"})
        self.assertEqual(code,200);self.assertEqual(d["provider"],"ollama")
        self.assertFalse(self.engine.auto_memory);self.assertEqual(self.engine.gemini_embed_model,"")
        self.assertIn("exactmarker",self.calls[-1][1])

    def test_public_complex_cloud_no_private_context(self):
        self.engine.save("private cloud leak marker","alpha")
        code,d=self.req("POST","/v1/chat",{"message":"Analyze this public topic","ns":"alpha","privacy":"public","allow_cloud":True})
        self.assertEqual(code,200);self.assertEqual(d["provider"],"cloud")
        self.assertNotIn("private cloud leak marker",self.calls[-1][1])

    def test_user_cannot_elevate_cloud_access_by_body(self):
        code,d=self.req("POST","/v1/chat",{"message":"Analyze public topic","privacy":"public","allow_cloud":True,"role":"owner","ns":"alpha"},"viewer-test-token")
        self.assertEqual(d["provider"],"ollama")

    def test_query_tool_works(self):
        code,d,error=self.mcp("brain_query",{"message":"Hello","ns":"alpha"},"viewer-test-token")
        self.assertFalse(error);self.assertEqual(d["provider"],"ollama")

    def test_unauthorized_operations_never_leak_events(self):
        self.assertEqual(self.req("GET","/v1/events",token="viewer-test-token")[0],403)

    def test_malformed_body(self):
        self.assertEqual(self.req("POST","/v1/remember",["bad"])[0],400)

    def test_role_field_cannot_override_access(self):
        self.assertEqual(self.req("POST","/v1/remember",{"ns":"alpha","text":"x","role":"owner"},"viewer-test-token")[0],403)

class RouterTests(unittest.TestCase):
    def test_local_fallback_after_cloud_transient(self):
        calls=[]
        def cloud(*_): calls.append("cloud");raise ProviderFailed(True)
        def local(*_): calls.append("local");return "ok"
        router=HybridRouter([Provider("cloud",False,cloud),Provider("local",True,local)],True)
        self.assertEqual(router.route("Design system","private memory",privacy="public",allow_cloud=True,principal_cloud=True)["provider"],"local")
        self.assertEqual(calls,["cloud","cloud","local"])

    def test_no_unauthorized_cloud_fallback(self):
        def fail(*_): raise ProviderFailed(True)
        r=HybridRouter([Provider("local",True,fail),Provider("cloud",False,lambda *_:self.fail())],True)
        with self.assertRaises(NoModel):
            r.route("private question","private",privacy="private",allow_cloud=True,principal_cloud=True)

    def test_rate_limit_cooldown(self):
        calls=[]
        def cloud(*_): calls.append(1);raise ProviderFailed(False,120)
        r=HybridRouter([Provider("cloud",False,cloud),Provider("local",True,lambda *_:"ok")],True,clock=lambda:100)
        for _ in range(2): self.assertEqual(r.route("Design project","",privacy="public",allow_cloud=True,principal_cloud=True)["provider"],"local")
        self.assertEqual(calls,[1])

    def test_output_validation_and_retry(self):
        results=iter(["","recovered"])
        r=HybridRouter([Provider("local",True,lambda *_:next(results))])
        self.assertEqual(r.route("hi","")["attempts"],2)

    def test_bounded_attempts(self):
        calls=[]
        def fail(*_): calls.append(1);raise ProviderFailed(True)
        r=HybridRouter([Provider("one",True,fail),Provider("two",True,fail),Provider("three",True,fail)])
        with self.assertRaises(NoModel): r.route("hi","")
        self.assertEqual(len(calls),4)

    def test_obvious_secret_kept_local(self):
        r=HybridRouter([Provider("local",True,lambda *_:"ok"),Provider("cloud",False,lambda *_:self.fail())],True)
        self.assertEqual(r.route("Analyze password: test","",privacy="public",allow_cloud=True,principal_cloud=True)["provider"],"local")

    def test_real_loopback_ollama_http_adapter(self):
        from types import SimpleNamespace
        seen=[]
        class MockOllama(BaseHTTPRequestHandler):
            def log_message(self,*_): pass
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                seen.append((self.path,body))
                payload=b'{"message":{"content":"mock model reply"}}'
                self.send_response(200); self.send_header("Content-Length",str(len(payload)))
                self.end_headers(); self.wfile.write(payload)
        srv=ThreadingHTTPServer(("127.0.0.1",0),MockOllama)
        t=threading.Thread(target=srv.serve_forever,daemon=True); t.start()
        try:
            engine=SimpleNamespace(ollama_url="http://127.0.0.1:"+str(srv.server_port),ollama_model="fake-test")
            r=HybridRouter([_local_provider(engine)])
            self.assertEqual(r.route("hello","local-only context")["reply"],"mock model reply")
            self.assertEqual(seen[0][0],"/api/chat")
            self.assertEqual(seen[0][1]["model"],"fake-test")
            self.assertIn("local-only context",seen[0][1]["messages"][0]["content"])
        finally:
            srv.shutdown();t.join();srv.server_close()

    def test_no_token_config_fails_closed(self):
        with patch.dict(os.environ,{},clear=True):
            with self.assertRaises(ValueError): AccessPolicy.from_env()

    def test_role_file_uses_hashed_token(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"roles.json"
            p.write_text(json.dumps({"principals":[{"subject":"v","role":"viewer","namespaces":["alpha"],"token_sha256":digest("test")}]}))
            with patch.dict(os.environ,{"SMEM_RBAC_FILE":str(p)}):
                pol=AccessPolicy.from_env()
            principal=pol.authenticate({"Authorization":"Bearer test"})
            self.assertEqual(principal.role,"viewer")
            with self.assertRaises(Forbidden): principal.require("delete","alpha")

class EngineRecovery(unittest.TestCase):
    def test_fts_fallback_and_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            with SmartMemoryEngine(db_path=str(Path(td)/"x.db"),env_file="",auto_migrate=False) as engine:
                mid=engine.save("recovery beacon","test")
                if engine._fts_enabled:
                    engine._conn.execute("DROP TABLE memories_fts");engine._conn.commit()
                    self.assertTrue(any(x["id"]==mid for x in engine.retrieve("recovery beacon","test")))
                    with self.assertRaises(sqlite3.OperationalError): engine.update(mid,"different beacon","test")
                    self.assertEqual(engine.history(mid,"test")[-1]["status"],"active")

if __name__=="__main__": unittest.main()
