"""Private single-OS-account stdio launcher; no HTTP listener or hosted auth changes."""
import argparse
import asyncio
import importlib.util
import os
from pathlib import Path
import secrets
import sys

def deny_outbound(*_args, **_kw):
    raise RuntimeError("Local memory-only mode does not permit external inference")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True,help="Exact v1.9.0-beta.1 source checkout")
    parser.add_argument("--data",type=Path,required=True,help="New private Smart Brain local-only folder")
    args=parser.parse_args()
    if not args.source.is_absolute() or not args.data.is_absolute():
        parser.error("Use absolute source and data paths")
    source=args.source.resolve(strict=True)
    data=args.data
    if data.name != "SmartBrainClaudeLocal" or data.is_symlink():
        parser.error("Data must be a private, non-symlink SmartBrainClaudeLocal directory")
    os.umask(0o077)
    data.mkdir(mode=0o700,parents=True,exist_ok=True)
    if data.resolve()!=data:
        parser.error("Data path must be canonical and not traverse links")
    marker=data/"local-only.key"
    if not marker.exists():
        if any(data.iterdir()):
            parser.error("First launch requires an empty local data folder")
        fd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w",encoding="ascii") as f:
            f.write(secrets.token_hex(32))
    if marker.is_symlink() or not marker.is_file():
        parser.error("Invalid local key file")
    master=marker.read_text(encoding="ascii").strip()
    if len(bytes.fromhex(master))!=32:
        parser.error("Invalid local key")
    # Ignore legacy provider, shared store and cloud settings inherited from parent.
    for name in list(os.environ):
        if name.startswith("SMEM_") or name.startswith(("GEMINI_","OPENAI_","OLLAMA_")):
            os.environ.pop(name,None)
    spec=importlib.util.spec_from_file_location("smartbrain_local_source",source/"__init__.py",submodule_search_locations=[str(source)])
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    module.SmartMemoryEngine._http_post_json=deny_outbound
    from smartbrain_local_source.public_memory import PublicMemory
    from smartbrain_local_source.public_server import create_app
    from mcp.server.auth.middleware.auth_context import auth_context_var
    from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
    from mcp.server.auth.provider import AccessToken

    # The OS-launched private stdio pipe identifies its only local account.
    # Sentinel issuer/resource never contacted and never accepted over HTTP.
    issuer="https://local.invalid/"
    resource="https://local.invalid/mcp"
    client="private-local-stdio"
    class DisabledHostedVerifier:
        async def verify_token(self,token):
            return None
    store=PublicMemory(data/"memory",issuer,master,max_users=1)
    app=create_app(issuer,resource,client,store,verifier=DisabledHostedVerifier())
    async def run():
        token=auth_context_var.set(AuthenticatedUser(AccessToken(token="local-pipe-only",client_id=client,
          subject="private-local-os-account",resource=resource,
          scopes=["memory:read","memory:write","memory:delete"])))
        try:
            # No HTTP app is constructed or served.
            await app.run_stdio_async()
        finally:
            auth_context_var.reset(token)
    asyncio.run(run())

if __name__=="__main__":
    main()
