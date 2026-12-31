"""Bounded authenticated work admission and recovery (no external service)."""
import asyncio
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from unittest.mock import patch

from starlette.testclient import TestClient
import test_public_release as base_tests
from public_smem.public_server import PublicWorkQueue, create_app, make_http_app


async def wait_pending(queue, count):
    for _ in range(1000):
        if queue.admission.borrowed_tokens == count:
            return
        await asyncio.sleep(0.001)
    raise AssertionError(f"expected {count} admitted, got {queue.admission.borrowed_tokens}")


class QueueTests(unittest.IsolatedAsyncioTestCase):
    async def test_burst_rejected_and_recovers(self):
        q=PublicWorkQueue(1,1,2,1)
        gate=asyncio.Event()
        async def work(subject):
            async with q.slot(subject):
                await gate.wait()
                return subject
        first=asyncio.create_task(work("alice"))
        await wait_pending(q,1)
        second=asyncio.create_task(work("bob"))
        await wait_pending(q,2)
        with self.assertRaisesRegex(ValueError,"queue full; retry after 1 second"):
            await work("carol")
        gate.set()
        self.assertEqual(await asyncio.gather(first,second),["alice","bob"])
        self.assertEqual(await work("carol"),"carol")
        self.assertFalse(q.subjects)
        self.assertEqual(q.admission.borrowed_tokens,0)

    async def test_subject_lock_does_not_block_other_users(self):
        q=PublicWorkQueue(2,3,2,1)
        gate=asyncio.Event()
        async def hold():
            async with q.slot("alice"):
                await gate.wait()
        first=asyncio.create_task(hold())
        await wait_pending(q,1)
        second=asyncio.create_task(hold())
        await wait_pending(q,2)
        with self.assertRaisesRegex(ValueError,"per-subject queue full"):
            await hold()
        async with q.slot("bob"):
            self.assertEqual(q.running.borrowed_tokens,2)
        gate.set()
        await asyncio.gather(first,second)
        self.assertEqual(q.running.borrowed_tokens,0)

    async def test_timeout_and_cancellation_release_admission(self):
        q=PublicWorkQueue(1,2,3,0.02)
        gate=asyncio.Event()
        async def hold(subject):
            async with q.slot(subject):
                await gate.wait()
        first=asyncio.create_task(hold("alice"))
        await wait_pending(q,1)
        with self.assertRaisesRegex(ValueError,"wait timed out"):
            await hold("bob")
        second=asyncio.create_task(hold("carol"))
        await wait_pending(q,2)
        second.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await second
        self.assertEqual(q.admission.borrowed_tokens,1)
        gate.set()
        await first
        self.assertEqual(q.admission.borrowed_tokens,0)
        self.assertEqual(q.running.borrowed_tokens,0)
        self.assertFalse(q.subjects)

    async def test_running_sync_cancellation_keeps_permit_until_completion(self):
        q=PublicWorkQueue(1,1,2,1)
        started=threading.Event()
        release=threading.Event()
        executions=[]
        def running_mutation():
            executions.append(1)
            started.set()
            if not release.wait(3):
                raise RuntimeError("test did not release thread")
        task=asyncio.create_task(q.run_sync("alice",running_mutation))
        try:
            for _ in range(1000):
                if started.is_set():
                    break
                await asyncio.sleep(0.001)
            self.assertTrue(started.is_set())
            task.cancel()
            await asyncio.sleep(0.02)
            self.assertFalse(task.done())
            self.assertEqual(q.running.borrowed_tokens,1)
            self.assertEqual(q.admission.borrowed_tokens,1)
        finally:
            release.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(executions,[1])
        self.assertEqual(q.running.borrowed_tokens,0)
        self.assertEqual(await q.run_sync("alice",lambda:"recovered"),"recovered")

    async def test_error_releases_worker_and_never_retries(self):
        q=PublicWorkQueue(1,1,2,1)
        calls=[]
        def failing_mutation():
            calls.append(1)
            raise RuntimeError("simulated failure")
        with self.assertRaisesRegex(RuntimeError,"simulated failure"):
            await q.run_sync("alice",failing_mutation)
        self.assertEqual(calls,[1])
        self.assertEqual(await q.run_sync("alice",lambda:"recovered"),"recovered")
        self.assertFalse(q.subjects)

class HTTPQueueTests(unittest.TestCase):
    def test_http_backpressure_does_not_break_health_or_auth(self):
        base=base_tests.PublicTests()
        base.setUp()
        self.addCleanup(base.doCleanups)
        release=threading.Event()
        entered=threading.Event()
        original=base.store.open
        @contextmanager
        def hold_store(subject,**kwargs):
            if subject=="alice":
                entered.set()
                if not release.wait(5):
                    raise RuntimeError("test failed to release store")
            with original(subject,**kwargs) as memory:
                yield memory
        with patch.object(base.store,"open",side_effect=hold_store), patch.dict(os.environ,{
            "SMEM_TOOL_WORKERS":"1","SMEM_TOOL_QUEUE_SIZE":"1",
            "SMEM_TOOL_PENDING_PER_SUBJECT":"1","SMEM_TOOL_QUEUE_WAIT_SECONDS":"1"
        }):
            app=create_app(base.issuer,base.resource,"review-client",base.store,base.verifier)
            with TestClient(make_http_app(app),base_url="https://testserver") as client:
                def req(subject):
                    return client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/call",
                        "params":{"name":"memory_list","arguments":{}}},
                        headers={"Authorization":"Bearer "+base.token(sub=subject),
                                 "Accept":"application/json, text/event-stream"})
                with ThreadPoolExecutor(1) as executor:
                    work=executor.submit(req,"alice")
                    try:
                        self.assertTrue(entered.wait(3))
                        blocked=req("alice")
                        self.assertEqual(blocked.status_code,200)
                        self.assertTrue(blocked.json()["result"]["isError"])
                        self.assertIn("per-subject queue full",blocked.json()["result"]["content"][0]["text"])
                        self.assertEqual(client.get("/health").status_code,200)
                        self.assertEqual(client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/list"},
                            headers={"Accept":"application/json, text/event-stream"}).status_code,401)
                    finally:
                        release.set()
                    self.assertFalse(work.result(timeout=5).json()["result"].get("isError"))
                self.assertFalse(req("alice").json()["result"].get("isError"))
                self.assertFalse(req("bob").json()["result"].get("isError"))

if __name__=="__main__": unittest.main()
