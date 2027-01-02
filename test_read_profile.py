"""Read-result cache, auth boundary, cross-origin freshness and real MCP timing."""
import json
import time
import unittest
from contextlib import ExitStack
from unittest.mock import patch
import test_public_release as base
from test_shared_store import FakeStore
from public_smem.shared_store import SharedMemory
from public_smem.read_profile import ResponseCache
from public_smem.intelligence import Book, Details


class ReadCacheTests(unittest.TestCase):
    def setUp(self):
        self.fixture=base.PublicTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.remote=FakeStore()
        self.stores=[SharedMemory(self.fixture.issuer,"ab"*32,self.remote) for _ in range(2)]
        self.clients=[self.stack.enter_context(base.TestClient(
            base.make_http_app(base.create_app(self.fixture.issuer,self.fixture.resource,
                "review-client",s,self.fixture.verifier)),base_url="https://testserver")) for s in self.stores]
        self.token=self.fixture.token()

    def call(self,name,args=None,idx=0,token=None,ok=True):
        r=self.clients[idx].post("/mcp",headers={"Accept":"application/json, text/event-stream",
            "Authorization":"Bearer "+(self.token if token is None else token)},json={"jsonrpc":"2.0","id":1,
            "method":"tools/call","params":{"name":name,"arguments":args or {}}})
        if not ok:
            self.assertTrue(r.status_code!=200 or r.json().get("error") or r.json().get("result",{}).get("isError"),r.text)
            return None
        self.assertEqual(r.status_code,200,r.text)
        result=r.json()["result"]
        self.assertFalse(result.get("isError"),result)
        self.last_response=result
        return result.get("structuredContent") or json.loads(result["content"][0]["text"])

    def test_mcp_hits_profile_and_cross_authority_freshness(self):
        row=self.call("memory_remember",{"text":"Blue record","ns":"sample","details":{"key":"color"}})
        a={"ns":"sample","query":"record","top_k":1}
        first=self.call("memory_search",a)
        remote_count=len(self.remote.calls)
        with patch.object(self.stores[0],"_open_snapshot",side_effect=AssertionError("cache hit expected")):
            self.assertEqual(self.call("memory_search",a),first)
        self.assertEqual(len(self.remote.calls),remote_count+1)
        with patch.object(self.remote,"admit",side_effect=ValueError("Shared rate limit reached; retry after 2 seconds")):
            self.call("memory_search",a,ok=False)
        # Different arguments have distinct results.
        self.assertEqual(self.call("memory_search",dict(a,query="nothing"))["total_matches"],0)
        self.assertEqual(self.call("memory_search",dict(a,ns="elsewhere"))["total_matches"],0)
        self.assertEqual(self.call("memory_search",a,token=self.fixture.token("bob"))["total_matches"],0)
        # A different client scope is authorized independently.
        self.assertEqual(self.call("memory_search",a,token=self.fixture.token(scope="memory:read")),first)
        self.call("memory_search",a,token=self.fixture.token(scope="memory:write"),ok=False)
        changed=self.call("memory_update",{"id":row["id"],"ns":"sample","text":"Green record"},idx=1)
        latest=self.call("memory_search",a)
        self.assertEqual(latest["memories"][0]["id"],changed["id"])
        self.assertEqual(latest["memories"][0]["text"],"Green record")
        resume=self.call("project_resume",{"ns":"sample"})
        with patch.object(self.stores[0],"_open_snapshot",side_effect=AssertionError("resume should cache")):
            self.assertEqual(self.call("project_resume",{"ns":"sample"}),resume)
        report=self.call("performance_report")
        group={t["tool"]:t for t in report["recent"]}
        search=report["per_tool"]["memory_search"]
        self.assertGreaterEqual(search["read_cache"]["hit"],1)
        self.assertGreaterEqual(search["read_cache"]["miss"],2)
        for k in ("sdk_total_ms","sdk_output_conversion_ms","admission_ms","snapshot_fetch_ms"):
            self.assertIn(k,search["mean_phase_ms"])
        self.assertIn("sdk_output_conversion_ms",group["project_resume"]["timings_ms"])
        self.assertTrue(all(x>=0 for x in group["project_resume"]["timings_ms"].values()))

    def test_live_schema_description_legacy_and_modern_discovery(self):
        expected="One-command project continuation across AIs. Returns active decisions, pending tasks, conflicts, and next step."
        headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+self.token}
        for modern in (False,True):
            params={}
            request_headers=dict(headers)
            if modern:
                params["_meta"]={"io.modelcontextprotocol/protocolVersion":"2026-07-28",
                    "io.modelcontextprotocol/clientCapabilities":{},
                    "io.modelcontextprotocol/clientInfo":{"name":"schema-test","version":"1.0"}}
                request_headers.update({"MCP-Protocol-Version":"2026-07-28","Mcp-Method":"tools/list"})
            response=self.clients[0].post("/mcp",headers=request_headers,json={
                "jsonrpc":"2.0","id":1,"method":"tools/list","params":params})
            self.assertEqual(response.status_code,200,response.text)
            tools=response.json()["result"]["tools"]
            self.assertEqual(len(tools),26)
            item=next(t for t in tools if t["name"]=="project_resume")
            self.assertEqual(item["description"],expected)
            self.assertIn("full",item["inputSchema"]["properties"])

    def test_inline_read_telemetry_on_miss_and_hit(self):
        self.call("memory_remember",{"text":"Synthetic cache test","ns":"sample"})
        for name,args in (("memory_search",{"ns":"sample","query":"synthetic"}),("project_resume",{"ns":"sample"})):
            original=self.call(name,args)
            miss=self.last_response
            self.assertIs(miss["_meta"]["cache_hit"],False)
            self.assertIsInstance(miss["_meta"]["server_ms"],(int,float))
            self.assertGreaterEqual(miss["_meta"]["server_ms"],0)
            self.assertEqual(miss["_meta"]["timing_scope"],"origin_application")
            self.assertEqual(json.loads(miss["content"][1]["text"]),miss["_meta"])
            # Revalidate authority but skip opening the decrypted local DB.
            count=len(self.remote.calls)
            with patch.object(self.stores[0],"_open_snapshot",side_effect=AssertionError("hit must skip local DB")):
                self.assertEqual(self.call(name,args),original)
            hit=self.last_response
            self.assertIs(hit["_meta"]["cache_hit"],True)
            self.assertEqual(json.loads(hit["content"][1]["text"]),hit["_meta"])
            self.assertGreaterEqual(hit["_meta"]["server_ms"],0)
            self.assertEqual(len(self.remote.calls),count+1)
            if name=="project_resume":
                self.assertEqual(set(original),{"active_decisions","pending_tasks","pending_conflicts","next_step"})
        self.call("performance_report")
        self.assertNotIn("server_ms",self.last_response.get("_meta",{}))

    def test_corruption_or_unavailability_never_serves_stale(self):
        self.call("memory_remember",{"text":"record","ns":"sample"})
        a={"ns":"sample","query":"record"}
        self.call("memory_search",a)
        key=next(iter(self.remote.rows))
        version,data=self.remote.rows[key]
        # Fingerprint protects even a same-version mutation/corruption.
        self.remote.rows[key]=(version,data[:-1]+bytes([data[-1]^1]))
        self.call("memory_search",a,ok=False)
        self.remote.rows[key]=(version,data)
        self.call("memory_search",a)
        with patch.object(self.remote,"get",side_effect=RuntimeError("offline")):
            self.call("memory_search",a,ok=False)

    def test_conflict_and_denied_mutation_invalidate(self):
        self.call("memory_remember",{"text":"Blue record","ns":"sample","details":{"key":"color"}})
        a={"ns":"sample","query":"record"}
        self.call("memory_search",a)
        cache=self.stores[0]._read_cache
        self.assertGreater(len(cache.rows),0)
        result=self.call("memory_remember",{"text":"Wrong color","ns":"sample","details":{"key":"color"}})
        self.assertEqual(result["result"],"conflict")
        self.assertFalse(result["written"])
        self.assertEqual(len(cache.rows),0)

    def test_expiration_deadline_before_ttl(self):
        exp=int(time.time())+2
        self.call("memory_remember",{"text":"Temporary record","ns":"temp","details":{"expires":exp}})
        a={"ns":"temp","query":"record"}
        self.assertEqual(self.call("memory_search",a)["total_matches"],1)
        # Wait for the exact integer-second expiry, within the 5s maximum TTL.
        time.sleep(max(0,exp-time.time())+.03)
        self.assertEqual(self.call("memory_search",a)["total_matches"],0)


class BoundedCacheTests(unittest.TestCase):
    def test_limits_and_encryption(self):
        now=[10.0]
        c=ResponseCache(max_entries=1,max_bytes=1024,clock=lambda:now[0],wall=lambda:now[0])
        x=c.key("alice",["sample"])
        y=c.key("bob",["sample"])
        c.put(x,"alice",1,b"fingerprint",{"text":"private example"},12,10)
        self.assertEqual(c.get(x,1,b"fingerprint"),{"text":"private example"})
        self.assertNotIn(b"private example",next(iter(c.rows.values()))[-1])
        c.put(y,"bob",1,b"fingerprint",{"text":"second"},12,10)
        self.assertIsNone(c.get(x,1,b"fingerprint"))
        now[0]=12
        self.assertIsNone(c.get(y,1,b"fingerprint"))
