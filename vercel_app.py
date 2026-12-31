"""Vercel ASGI entrypoint for a personal, non-commercial synthetic test.

This wrapper never serves local persistent SQLite, never imports a model,
and does not connect or read credentials at module import / build time.
"""
from contextlib import asynccontextmanager
import importlib.util
import os
from pathlib import Path
import ssl
import sys
import tempfile
from urllib.parse import urlsplit

from anyio import to_thread
from fastapi import FastAPI
from psycopg.conninfo import conninfo_to_dict, make_conninfo

# Original project is a package at repository root. Explicitly load it under
# a private module name (same source files as the container, no code copied).
ROOT=Path(__file__).resolve().parent
NAME="smem_vercel_runtime"
if NAME not in sys.modules:
    spec=importlib.util.spec_from_file_location(NAME,ROOT/"__init__.py",
                                               submodule_search_locations=[str(ROOT)])
    mod=importlib.util.module_from_spec(spec)
    sys.modules[NAME]=mod
    spec.loader.exec_module(mod)
Public=__import__(NAME+".public_server",fromlist=["create_app","make_http_app"])
Pg=__import__(NAME+".postgres_store",fromlist=["postgres_memory"])

def staging_config(env):
    if env.get("SMEM_VERCEL_TEST_ONLY")!="true" or env.get("SMEM_STORAGE_MODE")!="postgres-v1":
        raise RuntimeError("Enable only an isolated personal PostgreSQL staging deployment")
    if env.get("SMEM_MIGRATION_VERIFIED")!="true":
        raise RuntimeError("Storage initialization and verified recovery required")
    if any(env.get(k) for k in ("SMEM_SHARED_URL","SMEM_STORE_TOKEN","SMEM_ORIGIN_TOKEN",
                                "SMEM_DB","SMEM_PG_ADMIN_DSN","SMEM_BACKUP_KEY")) or any(
            k.startswith("SMEM_RATE_LIMIT_") for k in env):
        raise RuntimeError("Conflicting legacy or privileged storage settings")
    keys=("SMEM_OAUTH_ISSUER","SMEM_PUBLIC_RESOURCE","SMEM_OAUTH_CLIENT_ID",
          "SMEM_PUBLIC_MASTER_KEY","SMEM_PG_STORE_ID","SMEM_PG_DSN","SMEM_PG_CA_PEM")
    if any(not env.get(k) for k in keys):
        raise RuntimeError("Missing isolated PostgreSQL/OAuth configuration")
    issuer=env["SMEM_OAUTH_ISSUER"].rstrip("/")+"/"
    resource=env["SMEM_PUBLIC_RESOURCE"]
    u=urlsplit(resource)
    if (u.scheme!="https" or not u.hostname or not u.hostname.endswith(".vercel.app")
            or u.username or u.password or u.port or u.query or u.fragment or u.path!="/mcp"):
        raise RuntimeError("Canonical isolated vercel.app HTTPS MCP resource required")
    try:
        opts=conninfo_to_dict(env["SMEM_PG_DSN"])
    except Exception:
        raise RuntimeError("Invalid PostgreSQL configuration") from None
    if (opts.get("sslmode")!="verify-full" or opts.get("port")!="6543"
            or not opts.get("host","").endswith(".pooler.supabase.com")
            or opts.get("hostaddr") or not opts.get("user") or not opts.get("password")):
        raise RuntimeError("Supabase transaction pooler and TLS verify-full required")
    ca=env["SMEM_PG_CA_PEM"]
    try:
        ssl.create_default_context(cadata=ca)
    except Exception:
        raise RuntimeError("Invalid PostgreSQL CA certificate") from None
    return issuer,resource,env["SMEM_OAUTH_CLIENT_ID"],env["SMEM_PUBLIC_MASTER_KEY"],env["SMEM_PG_STORE_ID"],env["SMEM_PG_DSN"],ca

def build_app(*, env=None, store_factory=Pg.postgres_memory, verifier_factory=None):
    # Injectable only by local tests. Exported production ASGI app always uses
    # real TLS PostgreSQL and normal signed OAuth verification.
    @asynccontextmanager
    async def lifespan(outer):
        cfg=staging_config(os.environ if env is None else env)
        issuer,resource,client_id,master,store_id,dsn,ca=cfg
        with tempfile.TemporaryDirectory(prefix="smem-vercel-ca-") as tmp:
            path=Path(tmp)/"supabase-ca.pem"
            path.write_text(ca,encoding="ascii")
            path.chmod(0o600)
            dsn=make_conninfo(dsn,sslrootcert=str(path))
            # Do not leave DB/network calls on the ASGI event loop.
            store=await to_thread.run_sync(store_factory,issuer,master,store_id,dsn)
            verifier=verifier_factory(issuer,resource,client_id) if verifier_factory else None
            mcp=Public.create_app(issuer,resource,client_id,store,verifier=verifier)
            inner=Public.make_http_app(mcp)
            async with inner.router.lifespan_context(inner):
                outer.state.inner=inner
                yield
            outer.state.inner=None

    outer=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)

    async def dispatch(scope,receive,send):
        async def no_cache(message):
            if message["type"]=="http.response.start":
                headers=[(k,v) for k,v in message.get("headers",[]) if k.lower() not in
                         (b"cache-control",b"cdn-cache-control",b"vercel-cdn-cache-control")]
                headers.extend([(b"cache-control",b"no-store"),(b"cdn-cache-control",b"no-store")])
                message=dict(message,headers=headers)
            await send(message)
        await outer.state.inner(scope,receive,no_cache)
    outer.mount("/",dispatch)
    return outer

app=build_app()
