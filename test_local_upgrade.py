"""Offline coverage for selection, startup fallback, calculator and inference contract."""
import asyncio
import importlib.util
import hashlib
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

ROOT = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("upgrade_smem", ROOT/"__init__.py", submodule_search_locations=[str(ROOT)])
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)
from upgrade_smem import local_model_runtime as lm, public_model as pm
from upgrade_smem.hybrid_router import NoModel
from upgrade_smem import local_inference as li

class FakeStream:
    def __init__(self, status=200, lines=(), headers=None, failure=None,
                 wait=False, gate=None, started=None):
        self.status_code=status
        self.headers=headers or {}
        self.lines=lines
        self.failure=failure
        self.wait=wait
        self.gate=gate
        self.started=started
        self.closed=False
    async def __aenter__(self): return self
    async def __aexit__(self,*_): self.closed=True
    async def aiter_lines(self):
        if self.wait:
            if self.started: self.started.set()
            await (self.gate or asyncio.Event()).wait()
        for line in self.lines: yield line
        if self.failure: raise self.failure

class FakeHTTPClient:
    def __init__(self,response): self.response=response
    async def __aenter__(self): return self
    async def __aexit__(self,*_): pass
    def stream(self,*_,**__): return self.response

def event(content="",finish=None):
    return "data: "+json.dumps({"choices":[{"delta":{"content":content},
                                             "finish_reason":finish}]})

class FakeProcess:
    def __init__(self):
        self.stopped=False
    def poll(self): return 0 if self.stopped else None
    def terminate(self): self.stopped=True
    def kill(self): self.stopped=True
    def wait(self, timeout): return 0

class UpgradeTests(unittest.TestCase):
    def test_choose_balanced(self):
        self.assertEqual(lm.profiles("auto", 420_000_000), (lm.BALANCED,lm.LITE))
    def test_low_memory_lite(self):
        self.assertEqual(lm.profiles("auto", 300_000_000), (lm.LITE,))
        self.assertEqual(lm.profiles("auto", None), (lm.LITE,))
        self.assertEqual(lm.profiles("lite", 500_000_000), (lm.LITE,))
    def test_verified_balanced_q8_profile_has_conservative_headroom(self):
        self.assertEqual(lm.profiles("balanced-q8", 700_000_000), (lm.BALANCED_Q8,))
        self.assertGreaterEqual(lm.BALANCED_Q8.min_headroom, 600_000_000)
        proc,profile=lm.start_model("balanced-q8",measure=lambda: 500_000_000,
           verify=lambda _:True,verify_server=lambda:True,
           launch=lambda *a,**k:self.fail("Q8 model must not launch with inadequate headroom"))
        self.assertIsNone(proc)
        self.assertIsNone(profile)

    def test_compact_profile_is_explicit_and_bounded(self):
        self.assertEqual(lm.profiles("compact-q4", 420_000_000), (lm.COMPACT,))
        self.assertNotIn(lm.COMPACT, lm.profiles("auto", 420_000_000))
        self.assertNotEqual(lm.COMPACT.path, lm.BALANCED_Q8.path)
        proc,profile=lm.start_model("compact-q4",measure=lambda: 290_000_000,
            verify=lambda _:True,verify_server=lambda:True,
            launch=lambda *a,**kw:self.fail("insufficient headroom"))
        self.assertIsNone(proc)
        self.assertIsNone(profile)

    def test_compact_digest_does_not_use_source_digest(self):
        with patch.dict(os.environ,{"SMEM_COMPACT_SHA256":"a"*64,
                                   "SMEM_LOCAL_MODEL_SHA256_BALANCED":"b"*64}):
            with patch.object(lm,"verify_file",return_value=False) as check:
                self.assertFalse(lm.verify_profile(lm.COMPACT))
                check.assert_called_once_with(lm.COMPACT.path, "a"*64)

    def test_bad_profile(self):
        with self.assertRaises(ValueError):
            lm.profiles("huge", 500_000_000)
    def test_headroom(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d)
            (root/"memory.max").write_text("500000000")
            (root/"memory.current").write_text("100000000")
            self.assertEqual(lm.memory_headroom(root),400_000_000)
            (root/"memory.max").write_text("max")
            self.assertIsNone(lm.memory_headroom(root))
    def test_model_digest_required_and_verified(self):
        with tempfile.TemporaryDirectory() as d:
            path=pathlib.Path(d)/"model.gguf"
            path.write_bytes(b"test artifact bytes")
            profile=lm.Profile("test",str(path),0,1,1,"TEST_MODEL_SHA256")
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
            with patch.dict("os.environ",{"TEST_MODEL_SHA256":digest}):
                self.assertTrue(lm.verify_profile(profile))
            with patch.dict("os.environ",{"TEST_MODEL_SHA256":"0"*64}):
                self.assertFalse(lm.verify_profile(profile))
            with patch.dict("os.environ",{},clear=True):
                self.assertFalse(lm.verify_profile(profile))
    def test_startup_fallback(self):
        launched=[]
        def spawn(args, **kwargs):
            p=FakeProcess()
            launched.append((args,p))
            return p
        values=iter(range(1000))
        proc, profile=lm.start_model("auto", measure=lambda: 420_000_000,
            check_ready=lambda: len(launched)==2,launch=spawn,
            clock=lambda:next(values),sleep=lambda _:None,verify=lambda _:True,
            verify_server=lambda:True)
        self.assertEqual(profile,lm.LITE)
        self.assertTrue(launched[0][1].stopped)
        self.assertIs(proc,launched[1][1])
        self.assertFalse(proc.stopped)
        self.assertIn("127.0.0.1",launched[0][0])
        lm.stop_model(proc)
        self.assertTrue(proc.stopped)
    def test_balanced_success(self):
        proc=FakeProcess()
        selected,profile=lm.start_model("auto",measure=lambda:430_000_000,
            check_ready=lambda:True,launch=lambda *a,**k:proc,verify=lambda _:True,
            verify_server=lambda:True)
        self.assertIs(selected,proc)
        self.assertEqual(profile,lm.BALANCED)
    def test_unsafe_headroom_no_process(self):
        proc,profile=lm.start_model("auto",measure=lambda:100_000_000,
            launch=lambda *a,**k:self.fail("must not start"))
        self.assertIsNone(proc)
        self.assertIsNone(profile)
    def test_calculator(self):
        with patch.object(pm,"_post",side_effect=AssertionError("must not call model")):
            r=pm.create_router(lm.BALANCED)
            for query,answer in [("8 + 4","12"),("12 - 4","8"),("7 × 8","56"),
                 ("0.1 + 0.2","0.3"),("12 ÷ 3","4"),("1/0","Division by zero is undefined.")]:
                result=r.route(query,"",allow_cloud=False)
                self.assertEqual(result["provider"],"local-calculator")
                self.assertEqual(result["reply"],answer)
    def test_inference_contract(self):
        payload={"choices":[{"message":{"content":"Batched test answer."},"finish_reason":"stop"}]}
        with patch.dict("os.environ", {"SMEM_PUBLIC_ALLOW_CLOUD":"false"}),patch.object(pm,"_post",return_value=payload) as post:
            r=pm.create_router(lm.BALANCED)
            result=r.route("Explain photosynthesis.","authorized facts",allow_cloud=False)
            self.assertEqual(result["provider"],"local-smollm2-360m")
            self.assertEqual(result["reply"],"Batched test answer.")
            self.assertEqual(post.call_args.args[0],"http://127.0.0.1:11435/v1/chat/completions")
            self.assertEqual(post.call_args.args[1]["model"],"smollm2-360m")
            self.assertIn("authorized facts",str(post.call_args.args[1]))
            self.assertLessEqual(post.call_args.args[3],22)
    def test_truncation_reported_not_hidden(self):
        payload={"choices":[{"message":{"content":"Incomplete answer"},"finish_reason":"length"}]}
        with patch.object(pm,"_post",return_value=payload):
            response=pm.create_router(lm.LITE).route("Explain a topic","")
            self.assertIn("response length limit",response["reply"])
            self.assertEqual(response["provider"],"local-smollm2-135m")
    def test_no_model_calculator_still_works(self):
        with patch.dict("os.environ",{"SMEM_PUBLIC_ALLOW_CLOUD":"false"}):
            r=pm.create_router(None)
            self.assertEqual(r.route("1+1","")["reply"],"2")
            with self.assertRaises(NoModel):
                r.route("Explain an idea","")

class LocalInferenceTests(unittest.IsolatedAsyncioTestCase):
    def fake_clients(self,*responses):
        pending=iter(responses)
        calls=[]
        def create(**_):
            response=next(pending)
            calls.append(response)
            return FakeHTTPClient(response)
        return create,calls

    async def test_streams_chunks_and_reports_progress(self):
        response=FakeStream(lines=[event("local "),event("response","stop"),
                                   "data: [DONE]"])
        factory,calls=self.fake_clients(response)
        chunks=[]
        async def progress(current,total,text): chunks.append((current,total,text))
        with patch.object(li.httpx,"AsyncClient",side_effect=factory):
            result=await li.LocalModelEngine("pinned-model").generate("question","private context",progress)
        self.assertEqual(result["reply"],"local response")
        self.assertEqual(result["attempts"],1)
        self.assertEqual(chunks,[(6,8000,"local "),(14,8000,"response")])
        self.assertTrue(calls[0].closed)

    async def test_role_only_null_content_is_valid_llamacpp_sse(self):
        role = 'data: ' + json.dumps({"choices": [{"delta": {"role": "assistant", "content": None}, "finish_reason": None}]})
        response=FakeStream(lines=[role,event("hello","stop"),"data: [DONE]"])
        factory,_=self.fake_clients(response)
        with patch.object(li.httpx,"AsyncClient",side_effect=factory):
            result=await li.LocalModelEngine("pinned-model").generate("question")
        self.assertEqual(result["reply"],"hello")

    async def test_stream_requires_terminal_event_and_done(self):
        for lines in ([event("partial")], [event("partial","stop")], [event("partial"),"data: [DONE]"]):
            response=FakeStream(lines=lines)
            factory,_=self.fake_clients(response)
            with patch.object(li.httpx,"AsyncClient",side_effect=factory):
                with self.assertRaisesRegex(NoModel,"before completion"):
                    await li.LocalModelEngine("pinned-model").generate("question")

    async def test_rate_limit_retries_with_bounded_fallback_delay(self):
        throttled=FakeStream(status=429,headers={"Retry-After":"nan"})
        success=FakeStream(lines=[event("ok","stop"),"data: [DONE]"])
        factory,calls=self.fake_clients(throttled,success)
        with patch.object(li.httpx,"AsyncClient",side_effect=factory), \
             patch.object(li.asyncio,"sleep",new_callable=AsyncMock) as sleep:
            result=await li.LocalModelEngine("pinned-model").generate("question")
        self.assertEqual(result["attempts"],2)
        self.assertEqual(len(calls),2)
        sleep.assert_awaited_once_with(0.25)

    async def test_malformed_stream_fails_without_retry(self):
        response=FakeStream(lines=['data: {"choices":[]}'])
        factory,calls=self.fake_clients(response)
        with patch.object(li.httpx,"AsyncClient",side_effect=factory):
            with self.assertRaisesRegex(NoModel,"invalid stream"):
                await li.LocalModelEngine("pinned-model").generate("question")
        self.assertEqual(len(calls),1)

    async def test_cancellation_closes_active_stream(self):
        response=FakeStream(lines=[event("partial")])
        factory,_=self.fake_clients(response)
        async def cancel(*_): raise asyncio.CancelledError
        with patch.object(li.httpx,"AsyncClient",side_effect=factory):
            with self.assertRaises(asyncio.CancelledError):
                await li.LocalModelEngine("pinned-model").generate("question",progress=cancel)
        self.assertTrue(response.closed)

    async def test_interrupted_partial_stream_is_not_replayed(self):
        response=FakeStream(lines=[event("partial")],failure=li.httpx.ReadError("disconnect"))
        factory,calls=self.fake_clients(response)
        with patch.object(li.httpx,"AsyncClient",side_effect=factory):
            with self.assertRaisesRegex(NoModel,"not retried"):
                await li.LocalModelEngine("pinned-model").generate("question")
        self.assertEqual(len(calls),1)

    async def test_total_timeout_cancels_stream(self):
        response=FakeStream(wait=True)
        factory,_=self.fake_clients(response)
        engine=li.LocalModelEngine("pinned-model")
        engine.timeout=0.01
        with patch.object(li.httpx,"AsyncClient",side_effect=factory):
            with self.assertRaisesRegex(NoModel,"timed out"):
                await engine.generate("question")
        self.assertTrue(response.closed)

    async def test_inference_requests_are_serialized(self):
        gate=asyncio.Event()
        started=asyncio.Event()
        first=FakeStream(lines=[event("first","stop"),"data: [DONE]"],
                         wait=True,gate=gate,started=started)
        second=FakeStream(lines=[event("second","stop"),"data: [DONE]"])
        factory,calls=self.fake_clients(first,second)
        engine=li.LocalModelEngine("pinned-model")
        with patch.object(li.httpx,"AsyncClient",side_effect=factory):
            task1=asyncio.create_task(engine.generate("first"))
            await started.wait()
            task2=asyncio.create_task(engine.generate("second"))
            await asyncio.sleep(0)
            self.assertEqual(len(calls),1)
            gate.set()
            results=await asyncio.gather(task1,task2)
        self.assertEqual([result["reply"] for result in results],["first","second"])
        self.assertEqual(len(calls),2)

class RealModelIntegrationTests(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(os.getenv("SMEM_RUN_REAL_MODEL_TESTS")=="true",
                         "requires an explicitly enabled, running verified local model")
    async def test_real_local_inference(self):
        engine=li.LocalModelEngine(os.getenv("SMEM_REAL_MODEL_ALIAS","smollm2-135m"))
        self.assertTrue(await engine.ready(),"Local llama.cpp health check failed")
        result=await engine.generate("Reply with one short word.")
        self.assertTrue(result["reply"].strip())
        self.assertEqual(result["provider"],"local-"+engine.model)


    @unittest.skipUnless(os.getenv("SMEM_RUN_REAL_MODEL_TESTS")=="true",
                         "requires an explicitly enabled, running verified local model")
    async def test_real_stream_cancellation_timeout_recovery(self):
        engine=li.LocalModelEngine(os.getenv("SMEM_REAL_MODEL_ALIAS","smollm2-135m"))
        chunks=[]
        async def progress(*args): chunks.append(args[-1])
        result=await engine.generate("Tell me what plants need to grow in one short sentence.",progress=progress)
        self.assertTrue(result["reply"].strip())
        self.assertGreater(len(chunks),1)
        async def cancel(*_): raise asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await engine.generate("List five colors and describe them.",progress=cancel)
        recovered=await engine.generate("Which is larger, 8 or 3?")
        self.assertTrue(recovered["reply"].strip())
        short=li.LocalModelEngine(engine.model)
        short.timeout=0.01
        with self.assertRaisesRegex(NoModel,"timed out"):
            await short.generate("Explain the solar system in detail.")
        self.assertTrue((await engine.generate("Describe the sky in one sentence."))["reply"].strip())

    @unittest.skipUnless(os.getenv("SMEM_RUN_REAL_MODEL_TESTS")=="true",
                         "requires an explicitly enabled, running verified local model")
    async def test_real_mcp_brain_query(self):
        # Use the same authenticated MCP entry point as a deployed client, with
        # generated signing keys and a disposable, isolated memory database.
        from test_public_release import PublicTests, create_app, make_http_app, TestClient
        from public_smem.local_inference import LocalModelEngine
        fixture=PublicTests()
        fixture.setUp()
        try:
            engine=LocalModelEngine(os.getenv("SMEM_REAL_MODEL_ALIAS","smollm2-135m"))
            app=create_app(fixture.issuer,fixture.resource,"review-client",fixture.store,
                           fixture.verifier,model_engine=engine)
            headers={"Accept":"application/json, text/event-stream","Authorization":"Bearer "+fixture.token()}
            with TestClient(make_http_app(app),base_url="https://testserver") as client:
                response=client.post("/mcp",headers=headers,json={"jsonrpc":"2.0","id":1,
                    "method":"tools/call","params":{"name":"brain_query","arguments":{
                        "message":"Which is larger, 8 or 3? Answer briefly.","include_memory":False}}})
                self.assertEqual(response.status_code,200,response.text)
                result=response.json()["result"]
                self.assertFalse(result.get("isError"),result)
                result=result.get("structuredContent") or json.loads(result["content"][0]["text"])
                self.assertTrue(result["reply"].strip())
                self.assertEqual(result["provider"],"local-"+engine.model)
        finally:
            fixture.doCleanups()

if __name__=="__main__":
    unittest.main()
