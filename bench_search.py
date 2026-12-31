"""Isolated authenticated MCP benchmarks using temporary synthetic databases.
Times include the test HTTP stack and token verification with a local test key.
No Railway traffic, remote authentication, chat generation or external network.
"""
import logging,time,statistics,math,threading
logging.disable(logging.CRITICAL)
import test_public_release as base
from public_smem.intelligence import Book,Details
from concurrent.futures import ThreadPoolExecutor
c=base.PublicTests()
c.setUp()
def seed(s,n):
    with c.store.open(s) as m, m._conn:
        b=Book(m,'demo')
        for i in range(n):
            b.save(f'Riverstone milestone {i} for the synthetic QA project','fact',Details(key=f'demo.{i}'))
    return c.token(sub=s)
def run(t,n,bar=None,query="Riverstone"):
    if bar:bar.wait(timeout=8)
    start=time.perf_counter()
    d=c.ok('memory_search',{'ns':'demo','query':query},t)
    elapsed=1000*(time.perf_counter()-start)
    assert d['total_matches']==n and len(d['memories'])==min(n,5),str(d)[:200]
    assert all(query in item['text'] for item in d['memories'])
    return elapsed
def stats(label,r):
    print(label,len(r),dict(zip(['min','mean','median','p95','max'],[round(v,2) for v in [min(r),statistics.mean(r),statistics.median(r),sorted(r)[math.ceil(len(r)*.95)-1],max(r)]])),flush=True)
try:
    for n in [1,100,500]:
        t=seed('scale'+str(n),n)
        stats("uncached "+str(n),[run(t,n,query=q) for q in ("synthetic","milestone","project","Riverstone")])
        stats("repeated "+str(n),[run(t,n) for _ in range(7)])
    ts=[seed('user'+str(i),100) for i in range(10)]
    for t in ts:run(t,100)
    stats("serial",[run(t,100) for t in ts])
    with ThreadPoolExecutor(max_workers=10) as pool:
        r=[]
        for _ in range(6):
            bar=threading.Barrier(10)
            r.extend(pool.map(lambda t:run(t,100,bar),ts))
        stats('parallel',r)
finally:
    c.doCleanups()
