"""Repeatable local, authenticated in-process MCP load benchmark.

This uses a temporary store and generated test keys only. It does not measure
Railway, Auth0 network latency, or inference. Environment overrides are for
this disposable benchmark app only, not public hosting or quota bypass.
"""
import json
import logging
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import test_public_release as base
from public_smem.intelligence import Book, Details

logging.disable(logging.CRITICAL)

def run(subjects=32,records=100,requests=128,concurrencies=(1,2,4,8,16,32)):
    env={"SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE":"1000",
         "SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE":"60000",
         "SMEM_TOOL_WORKERS":"2","SMEM_TOOL_QUEUE_SIZE":"16",
         "SMEM_TOOL_PENDING_PER_SUBJECT":"4","SMEM_TOOL_QUEUE_WAIT_SECONDS":"5"}
    test=base.PublicTests()
    with patch.dict("os.environ",env):
        test.setUp()
    try:
        tokens=[]
        for i in range(subjects):
            subject=f"bench-{i}"
            with test.store.open(subject) as memory,memory._conn:
                book=Book(memory,"demo")
                for j in range(records):
                    book.save(f"Riverstone milestone {j} for synthetic participant {i}",
                              "fact",Details(key=f"bench.{j}"))
            tokens.append(test.token(sub=subject))
        def request(i):
            start=time.perf_counter()
            result=test.call("memory_search",{"ns":"demo","query":"Riverstone"},tokens[i%subjects])
            elapsed=(time.perf_counter()-start)*1000
            if result.get("isError"):
                message=result["content"][0]["text"]
                if "queue" not in message:
                    raise AssertionError(message)
                return False,elapsed
            content=result.get("structuredContent") or json.loads(result["content"][0]["text"])
            assert content["total_matches"]==records and len(content["memories"])==min(records,5),content
            assert all(f"participant {i%subjects}" in r["text"] for r in content["memories"]),content
            return True,elapsed
        for i in range(subjects):
            assert request(i)[0]
        print(json.dumps({"subjects":subjects,"records_per_subject":records,"requests_per_round":requests,
                          "test_workers":2,"test_queue_size":16,"scope":"local in-process MCP; no external network"}),flush=True)
        for concurrency in concurrencies:
            start=time.perf_counter()
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                outcomes=list(pool.map(request,range(requests)))
            elapsed=time.perf_counter()-start
            samples=sorted(ms for accepted,ms in outcomes if accepted)
            print(json.dumps({"concurrency":concurrency,"accepted":len(samples),
                "rejected":requests-len(samples),"seconds":round(elapsed,3),
                "accepted_per_second":round(len(samples)/elapsed,2),
                "p50_ms":round(statistics.median(samples),2) if samples else None,
                "p95_ms":round(samples[math.ceil(len(samples)*.95)-1],2) if samples else None}),flush=True)
        assert request(0)[0],"queue did not recover"
        print("Post-load recovery PASS",flush=True)
    finally:
        test.doCleanups()

if __name__=="__main__":
    run()
