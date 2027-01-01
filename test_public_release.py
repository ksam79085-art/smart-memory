"""Offline memory-only public MCP regression tests with temporary encrypted data and generated JWTs."""
import importlib.util
import os
import pathlib
import tempfile
import time
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from unittest.mock import patch

ROOT=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("public_smem",ROOT/"__init__.py",submodule_search_locations=[str(ROOT)])
mod=importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name]=mod
spec.loader.exec_module(mod)
from public_smem.public_auth import PublicVerifier
from public_smem.public_memory import PublicMemory
from public_smem.public_server import PublicRateLimiter, MCPRejectionDiagnostics, create_app, make_http_app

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
        app=create_app(self.issuer,self.resource,"review-client",self.store,self.verifier)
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

    def modern_rpc(self,method,params=None,token=None,name=None):
        params=dict(params or {})
        params["_meta"]={
            "io.modelcontextprotocol/protocolVersion":"2026-07-28",
            "io.modelcontextprotocol/clientCapabilities":{},
            "io.modelcontextprotocol/clientInfo":{"name":"synthetic-test","version":"1.0"},
        }
        headers={"Accept":"application/json, text/event-stream",
                 "MCP-Protocol-Version":"2026-07-28","Mcp-Method":method}
        if name:
            headers["Mcp-Name"]=name
        if token:
            headers["Authorization"]="Bearer "+token
        return self.client.post("/mcp",json={"jsonrpc":"2.0","id":1,
            "method":method,"params":params},headers=headers)

    def modern_tool(self,name,args,token):
        response=self.modern_rpc("tools/call",{"name":name,"arguments":args},
                                 token=token,name=name)
        self.assertEqual(response.status_code,200,response.text)
        result=response.json()["result"]
        self.assertFalse(result.get("isError"),result)
        return result.get("structuredContent") or __import__("json").loads(result["content"][0]["text"])

    def test_migration_write_freeze_preserves_read_and_history(self):
        ns="synthetic-freeze"
        mid=self.ok("memory_remember",{"text":"synthetic original","ns":ns})["id"]
        before=self.ok("memory_list",{"ns":ns})
        with patch.dict(os.environ,{"SMEM_WRITES_FROZEN":"true"}):
            frozen=create_app(self.issuer,self.resource,"review-client",self.store,self.verifier)
        first=self.client
        try:
            with TestClient(make_http_app(frozen),base_url="https://testserver") as client:
                self.client=client
                self.assertEqual(self.ok("memory_list",{"ns":ns})["snapshot"],before["snapshot"])
                for name,args in (
                    ("memory_remember",{"ns":ns,"text":"must not save"}),
                    ("memory_update",{"ns":ns,"id":mid,"text":"must not update"}),
                    ("memory_delete",{"ns":ns,"id":mid,"expected_current_id":mid}),
                    ("memory_restore",{"ns":ns,"id":mid,"previous_id":mid}),
                    ("undo_change",{"ns":ns,"id":mid,"preview":False}),
                ):
                    result=self.call(name,args)
                    self.assertTrue(result.get("isError"),result)
                    self.assertIn("writes are temporarily paused",str(result))
                self.assertEqual(self.ok("memory_list",{"ns":ns})["snapshot"],before["snapshot"])
                self.assertEqual(self.ok("memory_history",{"ns":ns,"id":mid})["total"],1)
        finally:
            self.client=first
        self.assertEqual(self.ok("memory_update",{"ns":ns,"id":mid,"text":"after freeze"})["version"],2)

    def test_modern_discovery_and_legacy_both_work(self):
        token=self.token()
        r=self.modern_rpc("server/discover",token=token)
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn("2026-07-28",r.json()["result"]["supportedVersions"])
        listed=self.modern_rpc("tools/list",token=token)
        self.assertEqual(listed.status_code,200,listed.text)
        self.assertEqual(len(listed.json()["result"]["tools"]),26)
        legacy=self.rpc("tools/list",token=token)
        self.assertEqual(legacy.status_code,200,legacy.text)
        self.assertEqual({x["name"] for x in legacy.json()["result"]["tools"]},
                         {x["name"] for x in listed.json()["result"]["tools"]})

    def test_modern_auth_write_and_isolation(self):
        self.assertEqual(self.modern_rpc("server/discover").status_code,401)
        a=self.token(sub="synthetic-modern-a")
        b=self.token(sub="synthetic-modern-b")
        mid=self.modern_tool("memory_remember",{"ns":"sdk2-test","text":"favorite fruit mango",
            "details":{"key":"test.fruit","source":"synthetic"}},a)["id"]
        matched=self.modern_tool("memory_search",{"ns":"sdk2-test","query":"pasandida phal"},a)
        self.assertEqual(matched["memories"][0]["id"],mid)
        self.assertEqual(self.modern_tool("memory_list",{"ns":"sdk2-test"},b)["total"],0)
        updated=self.modern_tool("memory_update",{"ns":"sdk2-test","id":mid,
            "text":"favorite fruit banana"},a)
        self.assertEqual(updated["original_source"],"synthetic")
        self.assertEqual(updated["correction_source"],"user correction")
        readonly=self.token(sub="synthetic-modern-a",scope="memory:read")
        denied=self.modern_rpc("tools/call",{"name":"memory_remember","arguments":{
            "ns":"sdk2-test","text":"forbidden"}},token=readonly,name="memory_remember")
        self.assertTrue(denied.status_code!=200 or denied.json().get("error")
                        or denied.json().get("result",{}).get("isError"),denied.text)


    def test_modern_all_26_tools(self):
        ns="synthetic-sdk2-all"
        token=self.token(sub="synthetic-sdk2-all")
        seen=set()
        def call(name,args=None):
            seen.add(name)
            return self.modern_tool(name,args or {},token)
        a=call("memory_remember",{"ns":ns,"text":"favorite fruit mango",
            "details":{"key":"test.fruit","source":"synthetic"}})["id"]
        self.assertEqual(call("memory_search",{"ns":ns,"query":"पसंदीदा फल"})["total_matches"],1)
        b=call("memory_update",{"ns":ns,"id":a,"text":"favorite fruit banana"})["id"]
        self.assertEqual(call("memory_list",{"ns":ns})["total"],1)
        self.assertEqual(call("memory_history",{"ns":ns,"id":b})["total"],2)
        self.assertEqual(call("memory_check",{"ns":ns,"key":"test.fruit","claim":"favorite fruit banana"})["verdict"],"matches_saved")
        self.assertTrue(call("memory_restore",{"ns":ns,"id":b,"previous_id":a,"preview":True})["preview"])
        self.assertTrue(call("undo_change",{"ns":ns,"id":b,"preview":True})["preview"])
        self.assertTrue(call("memory_delete",{"ns":ns,"id":b,"preview":True})["preview"])
        call("memory_graph",{"ns":ns,"id":b,"depth":1})
        self.assertFalse(call("memory_handoff",{"ns":ns,"ids":[b],"redacted":True})["sent"])
        call("project_resume",{"ns":ns})
        call("project_run",{"ns":ns,"steps":["profile","alerts","resume","review"]})
        call("privacy_scan",{"body":"Synthetic Email: demo@example.com"})
        call("answer_review",{"body":"8 + 4 = 13"})
        call("prompt_review",{"goal":"Synthetic project plan"})
        call("what_if",{"scenarios":[{"name":"sample","units":10,
             "value_per_unit":500,"cost_per_unit":300,"overhead":500}]})
        call("compare_answers",{"input_tokens":100,"output_tokens":100,
            "options":[{"name":"A","answer":"green"},{"name":"B","answer":"blue"}],
            "required":["green"]})
        call("document_check",{"fields":[{"document":"synthetic","key":"total",
             "value":"100","location":"p1"}]})
        call("review_evidence",{"items":[{"claim":"synthetic","source":"fixture",
             "excerpt":"synthetic","relation":"supports"}]})
        call("proof_of_work",{"items":[{"requirement":"synthetic","expected":"PASS",
             "observed":"PASS","artifact":"fixture"}]})
        call("undo_preview",{"before":"Blue","after":"Green","current":"Green","target":"synthetic"})
        raw="Synthetic test only: sample color Green."
        preview=call("chat_preview",{"raw":raw})
        self.assertEqual(call("chat_import",{"ns":ns,"approved":True,"selected":[0],
              "raw":raw,"source":"synthetic","preview_id":preview["preview_id"]})["added"],1)
        call("preference_feedback",{"ns":ns,"approved":True,"topic":"format",
              "preference":"Synthetic concise bullets"})
        call("performance_report")
        self.assertEqual(len(seen),26)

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
    def test_allowed_mcp_clients_share_subject_memory(self):
        client_id="claude-mcp-client"
        verifier=PublicVerifier(self.issuer,self.resource,"review-client",self.verifier.jwks,
                                client_ids=[client_id])
        app=create_app(self.issuer,self.resource,"review-client",self.store,verifier,
                       client_ids=[client_id])
        with TestClient(make_http_app(app),base_url="https://testserver") as client:
            def call(name,args,token):
                response=client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/call",
                    "params":{"name":name,"arguments":args}},
                    headers={"Authorization":"Bearer "+token,"Accept":"application/json, text/event-stream"})
                self.assertEqual(response.status_code,200,response.text)
                result=response.json()["result"]
                if result.get("structuredContent"):
                    return result["structuredContent"]
                text=result["content"][0]["text"]
                try:
                    return __import__("json").loads(text)
                except __import__("json").JSONDecodeError:
                    return {"error":text}

            memory=call("memory_remember",{"text":"Shared through MCP","ns":"cross-ai"},
                        self.token(azp=client_id))
            self.assertIn("id",memory)
            tokens=(self.token(),self.token(azp=client_id))
            with ThreadPoolExecutor(max_workers=2) as pool:
                pending=[pool.submit(call,"memory_update",
                    {"id":memory["id"],"text":f"Concurrent update {index}","ns":"cross-ai"},token)
                    for index,token in enumerate(tokens)]
                outcomes=[future.result() for future in pending]
            successful=[value for value in outcomes if "id" in value]
            self.assertEqual(len(successful),1,outcomes)
            self.assertEqual(sum("error" in value for value in outcomes),1,outcomes)
            updated=successful[0]
            self.assertEqual(updated["previous_id"],memory["id"])
            versioned=call("memory_history",{"id":updated["id"],"ns":"cross-ai"},
                           self.token(azp=client_id))
            self.assertEqual(len(versioned["history"]),2)
            stale=call("memory_update",{"id":memory["id"],"text":"stale update","ns":"cross-ai"},
                       self.token(azp=client_id))
            self.assertIn("error",stale)
            primary=call("memory_list",{"ns":"cross-ai"},self.token())
            self.assertEqual(primary["memories"][0]["id"],updated["id"])
            isolated=call("memory_list",{"ns":"cross-ai"},self.token(sub="bob",azp=client_id))
            self.assertEqual(isolated["memories"],[])
            rejected=client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/list"},
                headers={"Authorization":"Bearer "+self.token(azp="unlisted-client"),
                         "Accept":"application/json, text/event-stream"})
            self.assertEqual(rejected.status_code,401)
    def test_approved_read_client_remains_read_only(self):
        client_id="observer-client"
        with patch.dict(os.environ,{"SMEM_APPROVED_READ_CLIENTS":client_id,
                                    "SMEM_SHARED_NAMESPACES":"default"}):
            verifier=PublicVerifier(self.issuer,self.resource,"review-client",self.verifier.jwks)
            app=create_app(self.issuer,self.resource,"review-client",self.store,verifier)
            with TestClient(make_http_app(app),base_url="https://testserver") as client:
                headers={"Authorization":"Bearer "+self.token(azp=client_id),
                         "Accept":"application/json, text/event-stream"}
                read=client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/call",
                    "params":{"name":"memory_list","arguments":{}}},headers=headers)
                self.assertEqual(read.status_code,200,read.text)
                write=client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/call",
                    "params":{"name":"memory_remember","arguments":{"text":"must not persist"}}},headers=headers)
                self.assertEqual(write.status_code,200,write.text)
                self.assertTrue(write.json()["result"]["isError"])
    def test_machine_token(self):
        self.assertEqual(self.rpc("tools/list",token=self.token(gty="client-credentials")).status_code,401)
    def test_expired(self):
        self.assertEqual(self.rpc("tools/list",token=self.token(exp=1)).status_code,401)
    def test_tools_and_metadata(self):
        r=self.rpc("tools/list",token=self.token()).json()["result"]["tools"]
        self.assertEqual({x["name"] for x in r},{"memory_remember","memory_search","memory_list","memory_update","memory_history","memory_delete","memory_restore","memory_graph","memory_handoff","memory_check","project_resume",
            "review_evidence","proof_of_work","prompt_review","answer_review","compare_answers",
            "what_if","document_check","privacy_scan","chat_preview","chat_import","project_run",
            "performance_report","undo_change","preference_feedback","undo_preview"})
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
    def test_existing_storage_directory_is_made_private(self):
        root=pathlib.Path(self.tmp.name)/"existing"
        root.mkdir(mode=0o755)
        os.chmod(root,0o755)
        PublicMemory(root,self.issuer,"cd"*32)
        self.assertEqual(root.stat().st_mode & 0o777,0o700)
    def test_storage_symlink_rejected(self):
        target=pathlib.Path(self.tmp.name)/"target"
        target.mkdir()
        link=pathlib.Path(self.tmp.name)/"link"
        link.symlink_to(target,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,"symbolic link"):
            PublicMemory(link,self.issuer,"cd"*32)
    def test_chain_delete(self):
        old=self.ok("memory_remember",{"text":"blue"})["id"]
        new=self.ok("memory_update",{"id":old,"text":"green"})["id"]
        self.assertEqual(len(self.ok("memory_history",{"id":new})["history"]),2)
        self.assertTrue(self.ok("memory_delete",{"id":old})["deleted"])
        self.assertEqual(self.ok("memory_history",{"id":new})["history"],[])
    def test_no_inference_tool_or_model_status(self):
        names={item["name"] for item in self.rpc("tools/list",token=self.token()).json()["result"]["tools"]}
        self.assertNotIn("brain_query",names)
        self.assertEqual(len(names),26)
        r=self.call("brain_query",{"message":"Calculate 8+4"})
        self.assertTrue(r["isError"],r)
        self.assertEqual(self.client.get("/health").json(),{"status":"ok"})
    def test_cloud_scope_never_advertised(self):
        with patch.dict(os.environ,{"SMEM_PUBLIC_ALLOW_CLOUD":"true"}):
            app=create_app(self.issuer,self.resource,"review-client",self.store,self.verifier)
            with TestClient(make_http_app(app),base_url="https://testserver") as c:
                scopes=c.get("/.well-known/oauth-protected-resource/mcp").json()["scopes_supported"]
                self.assertEqual(set(scopes),{"memory:read","memory:write","memory:delete"})
    def test_persistence_and_namespace_isolation(self):
        mid=self.ok("memory_remember",{"text":"Northstar","ns":"demo"})["id"]
        self.assertEqual(self.ok("memory_list",{"ns":"other"})["memories"],[])
        reopened=PublicMemory(self.tmp.name,self.issuer,"ab"*32)
        with reopened.open("alice") as m:
            self.assertEqual(m.list_namespace("demo")["memories"][0]["id"],mid)
    def test_rate_limit_still_enforced(self):
        with patch.dict(os.environ,{"SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE":"1"}):
            app=create_app(self.issuer,self.resource,"review-client",self.store,self.verifier)
            with TestClient(make_http_app(app),base_url="https://testserver") as client:
                def call():
                    return client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/call",
                        "params":{"name":"memory_list","arguments":{}}},
                        headers={"Authorization":"Bearer "+self.token(sub="limit-test"),
                                 "Accept":"application/json, text/event-stream"}).json()["result"]
                self.assertFalse(call()["isError"])
                self.assertTrue(call()["isError"])
    def test_rate_limit_configuration_and_retry_window(self):
        clock=[100.0]
        limiter=PublicRateLimiter(2,3,clock=lambda:clock[0])
        limiter.consume("alice")
        clock[0]=110
        limiter.consume("alice")
        clock[0]=120
        with self.assertRaisesRegex(ValueError,"retry after 10 seconds"):
            limiter.consume("alice")
        clock[0]=130
        limiter.consume("alice")
        self.assertAlmostEqual(limiter.by_subject["alice"][0],0)
    def test_default_burst_refills_at_sustained_rate(self):
        clock=[100.0]
        limiter=PublicRateLimiter(12,120,subject_burst=40,clock=lambda:clock[0])
        for _ in range(40):
            limiter.consume("alice")
        with self.assertRaisesRegex(ValueError,"retry after 5 seconds"):
            limiter.consume("alice")
        limiter.consume("bob")
        clock[0]+=4
        with self.assertRaisesRegex(ValueError,"retry after 1 seconds"):
            limiter.consume("alice")
        clock[0]+=1
        limiter.consume("alice")
        with self.assertRaisesRegex(ValueError,"retry after 5 seconds"):
            limiter.consume("alice")
    def test_bucket_tracking_is_bounded_without_eviction_bypass(self):
        clock=[100.0]
        limiter=PublicRateLimiter(1,100,clock=lambda:clock[0])
        limiter.max_subjects=2
        limiter.consume("alice")
        limiter.consume("bob")
        with self.assertRaisesRegex(ValueError,"retry after 60 seconds"):
            limiter.consume("carol")
        with self.assertRaisesRegex(ValueError,"retry after 60 seconds"):
            limiter.consume("alice")
        clock[0]+=60
        limiter.consume("carol")
        self.assertEqual(list(limiter.by_subject),["carol"])
    def test_global_rate_limit_is_process_local_and_reports_retry(self):
        with patch.dict(os.environ,{"SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE":"10",
                                    "SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE":"2"}):
            app=create_app(self.issuer,self.resource,"review-client",self.store,self.verifier)
            with TestClient(make_http_app(app),base_url="https://testserver") as client:
                def call(subject):
                    response=client.post("/mcp",json={"jsonrpc":"2.0","id":1,
                        "method":"tools/call","params":{"name":"memory_list","arguments":{}}},
                        headers={"Authorization":"Bearer "+self.token(sub=subject),
                                 "Accept":"application/json, text/event-stream"})
                    return response
                self.assertEqual(call("alice").status_code,200)
                self.assertEqual(call("bob").status_code,200)
                blocked=call("carol")
                self.assertEqual(blocked.status_code,200)
                result=blocked.json()["result"]
                self.assertTrue(result["isError"])
                self.assertIn("retry after",result["content"][0]["text"])
    def test_rate_limit_is_atomic_under_concurrency(self):
        limiter=PublicRateLimiter(6,20,clock=lambda:100.0)
        def consume(_):
            try:
                limiter.consume("same-subject")
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=24) as pool:
            outcomes=list(pool.map(consume,range(24)))
        self.assertEqual(sum(outcomes),6)
        self.assertEqual(limiter.by_subject["same-subject"][0],0)
    def test_invalid_rate_or_worker_configuration_rejected(self):
        with patch.dict(os.environ,{"SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE":"0"}):
            with self.assertRaisesRegex(ValueError,"SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE"):
                create_app(self.issuer,self.resource,"review-client",self.store,self.verifier)
        with patch.dict(os.environ,{"SMEM_RATE_LIMIT_SUBJECT_BURST":"0"}):
            with self.assertRaisesRegex(ValueError,"SMEM_RATE_LIMIT_SUBJECT_BURST"):
                create_app(self.issuer,self.resource,"review-client",self.store,self.verifier)
        with patch.dict(os.environ,{"SMEM_TOOL_WORKERS":"65"}):
            with self.assertRaisesRegex(ValueError,"SMEM_TOOL_WORKERS"):
                create_app(self.issuer,self.resource,"review-client",self.store,self.verifier)
    def test_invalid_ns(self):
        self.assertTrue(self.call("memory_list",{"ns":"../other"})["isError"])
    def test_mcp_protocol_rejection_is_observable(self):
        headers={"Accept":"application/json, text/event-stream",
                 "Authorization":"Bearer "+self.token(),
                 "MCP-Protocol-Version":"2099-01-01"}
        with self.assertLogs("uvicorn.error",level="INFO") as captured:
            rejected=self.client.post("/mcp",json={"jsonrpc":"2.0","id":1,
                "method":"tools/list","params":{}},headers=headers)
        self.assertEqual(rejected.status_code,400)
        self.assertTrue(any("category=protocol_version" in line
                            for line in captured.output),captured.output)
        self.assertEqual(self.rpc("tools/list",token=self.token()).status_code,200)

    def test_legacy_not_mounted(self):
        r=self.client.post("/mcp/old-secret",json={})
        self.assertEqual(r.status_code,404)


class MCPRejectionDiagnosticsTests(unittest.TestCase):
    def test_classification_never_includes_raw_detail(self):
        import json
        marker = "SECRET_SYNTHETIC_MARKER"
        for detail, expected in (
            ("Unsupported protocol version " + marker, "protocol_version"),
            ("Missing session ID " + marker, "session"),
            ("Parse error " + marker, "invalid_json"),
            ("Unrecognized message " + marker, "unclassified"),
        ):
            body=json.dumps({"jsonrpc":"2.0","error":{"message":detail}}).encode()
            self.assertEqual(MCPRejectionDiagnostics.reason(body),expected)
        self.assertEqual(MCPRejectionDiagnostics.reason(b"not json"),"unclassified")

    def test_exact_response_and_bounded_logging(self):
        from starlette.applications import Starlette
        from starlette.routing import Route
        from starlette.responses import JSONResponse
        marker="SECRET_SYNTHETIC_MARKER"
        async def rejected(request):
            return JSONResponse({"jsonrpc":"2.0","error":{"code":-32600,
                "message":"Unsupported protocol version "+marker}}, status_code=400)
        app=Starlette(routes=[Route("/mcp",rejected,methods=["POST"])])
        with TestClient(app) as plain:
            expected=plain.post("/mcp",json={"synthetic":marker})
        observed_app=Starlette(routes=[Route("/mcp",rejected,methods=["POST"])])
        observed_app.add_middleware(MCPRejectionDiagnostics)
        with TestClient(observed_app) as client, self.assertLogs("uvicorn.error",level="INFO") as captured:
            for _ in range(2):
                got=client.post("/mcp",json={"synthetic":marker})
                self.assertEqual(got.status_code,expected.status_code)
                self.assertEqual(got.content,expected.content)
                self.assertEqual(got.headers,expected.headers)
        self.assertEqual(len(captured.output),1)
        self.assertIn("category=protocol_version",captured.output[0])
        self.assertNotIn(marker,captured.output[0])

    def test_oversize_response_is_preserved_but_not_logged_raw(self):
        from starlette.applications import Starlette
        from starlette.routing import Route
        from starlette.responses import JSONResponse
        marker="SECRET_SYNTHETIC_MARKER"
        async def rejected(request):
            return JSONResponse({"error":{"message":marker*300}},status_code=400)
        app=Starlette(routes=[Route("/mcp",rejected,methods=["POST"])])
        app.add_middleware(MCPRejectionDiagnostics)
        with TestClient(app) as client,self.assertLogs("uvicorn.error",level="INFO") as captured:
            response=client.post("/mcp")
        self.assertEqual(response.status_code,400)
        self.assertIn(marker,response.text)
        self.assertIn("category=unclassified",captured.output[0])
        self.assertNotIn(marker,captured.output[0])

if __name__=="__main__": unittest.main()
