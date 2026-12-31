// All origins use one state authority. A state failure must never start a new local DB.
const maxBytes = 4194304 + 28;
const fail = status => new Response(null, {status, headers:{"Cache-Control":"no-store"}});
const versioned = (version, body=null) => new Response(body, {headers:{
  "X-Version":String(version), "Cache-Control":"no-store", "Content-Type":"application/octet-stream"
}});

export class Memory {
  constructor(ctx) {
    this.storage = ctx.storage;
    this.db = ctx.storage.sql;
  }
  async fetch(request) {
    const path = new URL(request.url).pathname;
    if (path.startsWith("/internal/admit/") && request.method==="POST") {
      // A single budget across both backends, only after JWT verification.
      const id = path.split("/").pop(), now = Date.now();
      this.db.exec("CREATE TABLE IF NOT EXISTS budget(owner TEXT, ts INTEGER)");
      this.db.exec("DELETE FROM budget WHERE ts <= ?", now-60000);
      const row = this.db.exec("SELECT COUNT(*) AS n, SUM(owner=?) AS perUser FROM budget",id).one();
      if (row.n>=120 || row.perUser>=12) return fail(429);
      this.db.exec("INSERT INTO budget VALUES(?,?)",id,now);
      return fail(200);
    }
    const body = request.method==="PUT" ? await request.arrayBuffer() : null;
    if (body && (body.byteLength<29 || body.byteLength>maxBytes)) return fail(413);
    this.db.exec("CREATE TABLE IF NOT EXISTS blocks(idx INTEGER PRIMARY KEY, version INTEGER, data BLOB)");
    const v = this.db.exec("SELECT COALESCE(MAX(version),0) AS v FROM blocks").one().v;
    if (request.method==="GET") {
      if (v===0) return versioned(0);
      const parts = [...this.db.exec("SELECT data FROM blocks ORDER BY idx")].map(x=>x.data);
      return versioned(v,new Blob(parts));
    }
    if (!body || request.headers.get("If-Match")!==String(v)) return fail(409);
    this.storage.transactionSync(()=>{
      this.db.exec("DELETE FROM blocks");
      const chunk = 512*1024;
      for(let i=0; i<body.byteLength; i+=chunk)
        this.db.exec("INSERT INTO blocks VALUES(?,?,?)",i,v+1,body.slice(i,i+chunk));
    });
    return versioned(v+1);
  }
}

export function canReplay(method,body) {
  if (method==="GET") return true;
  if (method!=="POST") return false;
  try {
    const rpc=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(body));
    // Never retry tools/call, even if a client supplies misleading annotations.
    return ["initialize","tools/list","resources/list","prompts/list"].includes(rpc.method);
  } catch { return false; }
}

function origins(env) {
  return [[env.PRIMARY,".up.railway.app"],[env.SECONDARY,".onrender.com"]].map(([value,suffix])=>{
    const url=new URL(value);
    if (url.protocol!=="https:" || url.origin!==value || !url.hostname.endsWith(suffix) || url.port)
      throw Error("Invalid fixed origin");
    return url.origin;
  });
}

export async function route(req,env,send=fetch) {
  const url=new URL(req.url), path=url.pathname;
  if (url.search || !env.STORE_TOKEN || env.STORE_TOKEN.length<40) return fail(503);
  if (path.startsWith("/internal/")) {
    if (req.headers.get("Authorization")!=="Bearer "+env.STORE_TOKEN) return fail(403);
    const match=path.match(/^\/internal\/(data|admit)\/([a-f0-9]{64})$/);
    if(!match || !(match[1]==="admit"?["POST"]:["GET","PUT"]).includes(req.method)) return fail(400);
    if (req.method==="PUT" && !(Number(req.headers.get("content-length"))>0 &&
        Number(req.headers.get("content-length"))<=maxBytes)) return fail(413);
    const name=match[1]==="admit"?"global-budget":"db:"+match[2];
    return env.MEMORY.get(env.MEMORY.idFromName(name)).fetch(req);
  }
  if(!["/mcp","/mcp/","/.well-known/oauth-protected-resource/mcp","/.well-known/oauth-protected-resource","/health"].includes(path))
    return fail(404);
  if(req.method!=="GET" && !(req.method==="POST" && ["/mcp","/mcp/"].includes(path))) return fail(405);
  if (!env.ORIGIN_TOKEN || env.ORIGIN_TOKEN.length<40 || env.ORIGIN_TOKEN===env.STORE_TOKEN) return fail(503);
  const headers=new Headers();
  for (const h of ["authorization","accept","content-type","mcp-protocol-version","origin","mcp-session-id","last-event-id"])
    if(req.headers.has(h)) headers.set(h,req.headers.get(h));
  headers.set("x-smem-origin",env.ORIGIN_TOKEN);
  if (req.method==="POST" && !(Number(req.headers.get("content-length"))>0 &&
      Number(req.headers.get("content-length"))<=32768)) return fail(413);
  const body=req.method==="POST"?await req.arrayBuffer():null;
  if(body && body.byteLength>32768) return fail(413);
  for(const base of origins(env)) {
    // Probe before sending even one byte of a mutation. Do not follow redirects.
    try {
      const p=await send(base+"/ready/shared",{headers:{"x-smem-origin":env.ORIGIN_TOKEN},
        redirect:"manual",signal:AbortSignal.timeout(4000)});
      if(p.status!==200 || p.headers.get("X-SMEM-Store")!==env.STORE_ID || !env.STORE_ID) continue;
    } catch {continue;}
    if(path==="/health") return Response.json({status:"ok"});
    try {
      const r=await send(base+path,{method:req.method,headers,body,redirect:"manual",
        signal:AbortSignal.timeout(40000)});
      if(r.status>=300 && r.status<400) return fail(502);
      if([502,503,504].includes(r.status) && canReplay(req.method,body)) continue;
      const safe=new Headers({"cache-control":"no-store"});
      for(const h of ["content-type","www-authenticate","retry-after","mcp-session-id","mcp-protocol-version"])
        if(r.headers.has(h)) safe.set(h,r.headers.get(h));
      return new Response(r.body,{status:r.status,headers:safe});
    } catch {
      if(!canReplay(req.method,body)) return fail(502);
    }
  }
  return fail(503);
}
export default {async fetch(req,env){try{return await route(req,env)}catch{return fail(503)}}};
