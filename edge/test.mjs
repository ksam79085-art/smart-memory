import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {Memory,route} from "./worker.mjs";
const env={PRIMARY:"https://a.up.railway.app",SECONDARY:"https://b.onrender.com",
  STORE_TOKEN:"x".repeat(48),ORIGIN_TOKEN:"y".repeat(48),STORE_ID:"bound"};
function post(method="tools/call"){
  const body=JSON.stringify({jsonrpc:"2.0",method,params:{name:"memory_remember"}});
  return new Request("https://edge.example/mcp",{method:"POST",body,
    headers:{"Content-Length":String(body.length),Authorization:"Bearer synthetic"}});
}
const good=()=>new Response(null,{headers:{"X-SMEM-Store":"bound"}});
test("busy primary switches before mutation, token stays out of probe",async()=>{
  let calls=0;
  const r=await route(post(),env,async(url,init)=>{
    if(url.endsWith("shared")){
      assert.equal(new Headers(init.headers).has("authorization"),false);
      return url.startsWith(env.PRIMARY)?new Response(null,{status:429}):good();
    }
    assert.ok(url.startsWith(env.SECONDARY));calls++;return new Response("saved");
  });
  assert.equal(await r.text(),"saved");assert.equal(calls,1);
});
test("no replay of ambiguous write or API limit",async()=>{
  for(const status of [401,403,429,503]){
    let calls=0;
    const r=await route(post(),env,async url=>{
      if(url.endsWith("shared"))return good();
      calls++;return new Response(null,{status});
    });
    assert.equal(r.status,status);assert.equal(calls,1);
  }
});
test("discovery recovers on a different origin",async()=>{
  const r=await route(post("tools/list"),env,async url=>url.endsWith("shared")?good():
    new Response(null,{status:url.startsWith(env.PRIMARY)?503:200}));
  assert.equal(r.status,200);
});
test("mismatched storage and unauthorized storage requests fail closed",async()=>{
  const r=await route(post(),env,async url=>{
    assert.ok(url.endsWith("shared"));return new Response(null,{headers:{"X-SMEM-Store":"other"}});
  });
  assert.equal(r.status,503);
  assert.equal((await route(new Request("https://edge.example/internal/data/test"),env)).status,403);
});
function object(env={},clock=Date.now){
  const db=new DatabaseSync(":memory:");
  return new Memory({storage:{transactionSync:fn=>{db.exec("BEGIN");try{fn();db.exec("COMMIT");}catch(e){db.exec("ROLLBACK");throw e;}},
    sql:{exec:(sql,...args)=>{
      const r=db.prepare(sql).all(...args.map(v=>v instanceof ArrayBuffer?new Uint8Array(v):v));
      r.one=()=>r[0];return r;
    }}}},env,clock);
}
test("multi-block snapshot, stale writer rejection and recovery",async()=>{
  const o=object(),url="https://edge.example/internal/data/"+"a".repeat(64);
  const data=new Uint8Array(900000).fill(7);
  const put=v=>o.fetch(new Request(url,{method:"PUT",body:data,headers:{"if-match":String(v)}}));
  assert.equal((await put(0)).status,200);
  assert.equal((await put(0)).status,409);
  const r=await o.fetch(new Request(url));
  assert.deepEqual(new Uint8Array(await r.arrayBuffer()),data);
  assert.equal(r.headers.get("x-version"),"1");
  assert.equal((await put(1)).status,200);
});
test("one subject budget survives changing origin",async()=>{
  let now=1000000;
  const o=object({},()=>now);
  const use=id=>o.fetch(new Request("https://edge.example/internal/admit/"+id,{method:"POST"}));
  for(let i=0;i<40;i++) assert.equal((await use("a")).status,200);
  const blocked=await use("a");
  assert.equal(blocked.status,429);
  assert.equal(blocked.headers.get("Retry-After"),"5");
  assert.equal((await use("b")).status,200);
  now+=5000;
  assert.equal((await use("a")).status,200);
  assert.equal((await use("a")).status,429);
});

test("explicit limits preserve burst caps and global authority",async()=>{
  let now=1000000;
  const o=object({SMEM_RATE_LIMIT_SUBJECT_PER_MINUTE:"2",SMEM_RATE_LIMIT_GLOBAL_PER_MINUTE:"3"},()=>now);
  const use=id=>o.fetch(new Request("https://edge.example/internal/admit/"+id,{method:"POST"}));
  assert.equal((await use("a")).status,200);
  assert.equal((await use("a")).status,200);
  let blocked=await use("a");
  assert.equal(blocked.status,429);assert.equal(blocked.headers.get("Retry-After"),"30");
  assert.equal((await use("b")).status,200);
  blocked=await use("c");
  assert.equal(blocked.status,429);assert.equal(blocked.headers.get("Retry-After"),"20");
  now+=20000;
  assert.equal((await use("c")).status,200);
});

const pg={PRIMARY:env.PRIMARY,SECONDARY:env.SECONDARY,ORIGIN_TOKEN:env.ORIGIN_TOKEN,
  STORE_MODE:"postgres-v1", STORE_ID:"a".repeat(64)};
test("Postgres gateway checks binding, fails over before writes and blocks internal storage API",async()=>{
  const calls=[];
  const r=await route(post(),pg,async(url,init)=>{
    assert.equal(init.redirect,"manual");
    if(url.endsWith("/ready/shared")){
      assert.equal(new Headers(init.headers).has("authorization"),false);
      return url.startsWith(pg.PRIMARY)
        ? new Response(null,{status:503})
        : new Response(null,{headers:{"X-SMEM-Store":pg.STORE_ID}});
    }
    calls.push(url);
    assert.equal(new Headers(init.headers).get("authorization"),"Bearer synthetic");
    return new Response("ok");
  });
  assert.equal(r.status,200); assert.equal(calls.length,1); assert.ok(calls[0].startsWith(pg.SECONDARY));
  assert.equal((await route(new Request("https://edge.example/internal/data/test"),pg)).status,404);
  assert.equal((await route(post(),{...pg,STORE_TOKEN:"x".repeat(48)})).status,503);
});
test("Postgres gateway fails closed on wrong store, never replays a tool call",async()=>{
  assert.equal((await route(post(),pg,async()=>new Response(null,{headers:{"X-SMEM-Store":"b".repeat(64)}}))).status,503);
  let calls=0;
  const r=await route(post(),pg,async url=>{
    if(url.endsWith("/ready/shared"))return new Response(null,{headers:{"X-SMEM-Store":pg.STORE_ID}});
    calls++; throw Error("ambiguous write");
  });
  assert.equal(r.status,502);assert.equal(calls,1);
});
