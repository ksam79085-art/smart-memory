"""Offline tests for the public Smart Brain Ollama adapter."""
import asyncio
import json
import os
import unittest
from unittest.mock import patch

import httpx
import test_public_release as base
from public_smem import local_inference as li, public_server

CLIENT = httpx.AsyncClient
LOCAL = {"details": {"format": "gguf", "family": "qwen2"}}


class OllamaTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.calls = []
        self.info = LOCAL

        def handle(request):
            body = json.loads(request.content)
            self.calls.append((str(request.url), body))
            if request.url.path == "/api/show":
                return httpx.Response(200, json=self.info)
            events = [{"choices": [{"delta": {"content": c}, "finish_reason": f}]}
                      for c, f in [("Hello", None), ("!", None), ("", "stop")]]
            return httpx.Response(200, text="".join("data: "+json.dumps(e)+"\n\n"
                                  for e in events)+"data: [DONE]\n\n")

        def client(**kwargs):
            self.assertFalse(kwargs["trust_env"])
            self.assertFalse(kwargs["follow_redirects"])
            return CLIENT(transport=httpx.MockTransport(handle), **kwargs)
        self.enterContext(patch.object(li.httpx, "AsyncClient", client))
        self.engine = li.OllamaEngine()

    async def test_fixed_loopback_stream_and_identity(self):
        parts = []
        async def report(n, limit, chunk):
            parts.append(chunk)
        out = await self.engine.generate("Hi", "sample", report)
        self.assertEqual(out["provider"], "local-ollama/qwen2.5:1.5b")
        self.assertEqual(out["reply"], "Hello!")
        self.assertEqual(parts, ["Hello", "!"])
        self.assertEqual([c[0] for c in self.calls], ["http://127.0.0.1:11434/api/show",
                          "http://127.0.0.1:11434/v1/chat/completions"])
        self.assertEqual(self.calls[0][1], {"model":"qwen2.5:1.5b"})
        self.assertIn("sample", self.calls[1][1]["messages"][0]["content"])

    async def test_remote_or_invalid_refused_before_prompt(self):
        for info in [None, {}, {"details": "bad"}, dict(LOCAL, remote_host="https://example.org"),
                     dict(LOCAL, remote_model="remote"), {"details":{"format":"other"}}]:
            self.info = info
            with self.assertRaises(li.NoModel):
                await self.engine.generate("sensitive", "private")
        self.assertTrue(all(body == {"model": self.engine.model} for _, body in self.calls))

    async def test_cancel_and_recover(self):
        async def cancel(*args):
            raise asyncio.CancelledError
        with self.assertRaises(asyncio.CancelledError):
            await self.engine.generate("hello", progress=cancel)
        self.assertEqual((await self.engine.generate("hello"))["reply"], "Hello!")

    async def test_backend_selection_does_not_spawn_a_second_model(self):
        with patch.dict(os.environ, {"SMEM_LOCAL_BACKEND":"ollama", "OLLAMA_URL":"https://example.org",
                                     "OLLAMA_MODEL":"example:cloud"}), patch("public_smem.local_model_runtime.start_model") as start:
            proc, engine = public_server.configured_engine()
            self.assertIsNone(proc)
            start.assert_not_called()
            self.assertEqual(engine.base_url, "http://127.0.0.1:11434")
            self.assertEqual(engine.model, "qwen2.5:1.5b")
        with patch.dict(os.environ, {"SMEM_LOCAL_BACKEND":"unexpected"}):
            with self.assertRaises(ValueError):
                public_server.configured_engine()

    async def test_unreachable_does_not_fall_back(self):
        with patch.object(li.httpx, "AsyncClient", side_effect=httpx.ConnectError("offline")):
            self.assertFalse(await self.engine.ready())
            with self.assertRaises(li.NoModel):
                await self.engine.generate("test")

    async def test_authenticated_route_and_memory_survive_provider_failure(self):
        def exercise():
            fixture = base.PublicTests()
            fixture.setUp()
            try:
                app = base.create_app(fixture.issuer, fixture.resource, "review-client",
                                      fixture.store, fixture.verifier, model_engine=self.engine)
                with base.TestClient(base.make_http_app(app), base_url="https://testserver") as client:
                    fixture.client = client
                    self.assertEqual(fixture.rpc("tools/list").status_code, 401)
                    self.assertEqual(fixture.ok("brain_query", {"message":"Hi", "include_memory":False})["reply"], "Hello!")
                    self.info = {}
                    self.assertTrue(fixture.call("brain_query", {"message":"Hi"})["isError"])
                    self.assertEqual(fixture.ok("memory_list")["memories"], [])
            finally:
                fixture.doCleanups()
        await asyncio.to_thread(exercise)
