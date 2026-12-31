"""Opt-in real CPU model diagnostic. Uses only disposable synthetic MCP identities."""
import os
import asyncio,json,time
from test_public_release import PublicTests,create_app,make_http_app,TestClient
from public_smem.local_inference import LocalModelEngine
from public_smem.hybrid_router import NoModel
if os.getenv("SMEM_RUN_REAL_MODEL_TESTS") != "true":
    raise SystemExit("Explicitly enable SMEM_RUN_REAL_MODEL_TESTS=true with a verified local model")
ALIAS=os.getenv("SMEM_REAL_MODEL_ALIAS","smollm2-360m")
test=PublicTests(); test.setUp()
try:
 engine=LocalModelEngine(ALIAS)
 app=create_app(test.issuer,test.resource,'review-client',test.store,test.verifier,model_engine=engine)
 with TestClient(make_http_app(app),base_url='https://testserver') as client:
  headers={'Accept':'application/json, text/event-stream','Authorization':'Bearer '+test.token()}
  def call(name,args):
   t=time.monotonic()
   response=client.post('/mcp',headers=headers,json={'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':name,'arguments':args}})
   d=response.json(); print('MCP_CALL',name,'http',response.status_code,'seconds',round(time.monotonic()-t,3),json.dumps(d),flush=True)
   assert response.status_code==200 and not d['result'].get('isError'),response.text
   return d['result'].get('structuredContent') or json.loads(d['result']['content'][0]['text'])
  call('memory_remember',{'text':'The synthetic review project is called Orion.','ns':'test'})
  for prompt,use_memory in [('Reply with one short word: hello.',False),('Alice has two apples and buys three more. How many apples does she have?',False),('Which is larger, 8 or 3? Answer briefly.',False),('What is the name of the synthetic review project?',True)]:
   ret=call('brain_query',{'message':prompt,'include_memory':use_memory,'ns':'test'}); assert ret['provider']=='local-'+ALIAS and ret['reply']
finally:
 test.doCleanups()
async def real_checks():
 e=LocalModelEngine(ALIAS); assert await e.ready(); chunks=[]
 async def progress(n,m,chunk): chunks.append(chunk)
 t=time.monotonic(); d=await e.generate('Describe what plants need to grow in one short sentence.',progress=progress)
 print('REAL_STREAM',json.dumps({'chunks':len(chunks),'seconds':round(time.monotonic()-t,3),'reply':d['reply']}),flush=True); assert len(chunks)>1
 started=asyncio.Event()
 async def cancel_progress(*a): started.set(); raise asyncio.CancelledError
 try: await e.generate('List ten colors and explain each.',progress=cancel_progress)
 except asyncio.CancelledError: print('REAL_CANCEL PASS first_chunk=',started.is_set(),flush=True)
 else: raise RuntimeError('cancellation failed')
 assert started.is_set()
 d=await e.generate('Say red.'); print('REAL_AFTER_CANCEL',json.dumps(d),flush=True)
 slow=LocalModelEngine(ALIAS); slow.timeout=0.01
 try: await slow.generate('Explain the solar system in detail.')
 except NoModel as ex: print('REAL_TIMEOUT PASS',str(ex),flush=True); assert 'timed out' in str(ex)
 else: raise RuntimeError('timeout failed')
 d=await e.generate('Say blue.'); print('REAL_AFTER_TIMEOUT',json.dumps(d),flush=True)
asyncio.run(real_checks())
