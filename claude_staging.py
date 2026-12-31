"""Opt-in, ephemeral, strict read-only OAuth test server for Claude.

No production configuration, credentials, database, or model APIs are used.
Only exact configured audience, issuer and single authorized OAuth client.
"""
import os
import secrets
import tempfile
from urllib.parse import urlsplit
from .public_auth import PublicVerifier
from .public_memory import PublicMemory
from .public_server import create_app, make_http_app

RESOURCE="https://smart-brain-pr8-staging.onrender.com/mcp"
ALLOWED_KEYS={"SMEM_CLAUDE_STAGING_MODE","SMEM_CLAUDE_STAGING_ISSUER",
              "SMEM_CLAUDE_STAGING_RESOURCE","SMEM_CLAUDE_STAGING_CLIENT_ID"}

class ReadOnlyVerifier(PublicVerifier):
    def __init__(self,issuer,resource,client_id,jwks=None):
        super().__init__(issuer,resource,client_id,jwks=jwks)
        self.extra_readers.clear()

    def _verify(self,token):
        a=super()._verify(token)
        if not a or a.client_id!=self.client_id:
            return None
        # Auth0 access-token scopes can include OIDC identity scopes. They grant
        # no Smart Brain API permission and are removed before dispatch.
        if set(a.scopes)-{"openid","profile","email","address","phone"}!={"memory:read"}:
            return None
        a.scopes=["memory:read"]
        return a

def config():
    if any(k.startswith("SMEM_") and k not in ALLOWED_KEYS for k in os.environ):
        raise RuntimeError("Staging refuses other Smart Brain configuration")
    if os.environ.get("SMEM_CLAUDE_STAGING_MODE")!="readonly":
        raise RuntimeError("Explicit readonly staging switch required")
    issuer=os.environ["SMEM_CLAUDE_STAGING_ISSUER"]
    resource=os.environ["SMEM_CLAUDE_STAGING_RESOURCE"]
    client=os.environ["SMEM_CLAUDE_STAGING_CLIENT_ID"]
    u=urlsplit(issuer)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError("Canonical HTTPS issuer required")
    if resource!=RESOURCE:
        raise ValueError("OAuth audience must equal exact canonical staging MCP URL")
    if not client or not client.isalnum():
        raise ValueError("Separate staging OAuth client ID required")
    return issuer.rstrip("/")+"/",resource,client

def app_for(issuer,resource,client,store,jwks=None):
    verifier=ReadOnlyVerifier(issuer,resource,client,jwks=jwks)
    mcp=create_app(issuer,resource,client,store,verifier=verifier,
                   allowed_origins=["https://claude.ai"],read_only=True)
    return make_http_app(mcp,read_only=True)

def main():
    os.umask(0o077)
    issuer,resource,client=config()
    # Temp filesystem and random process-only encryption key. No imported memory.
    with tempfile.TemporaryDirectory(prefix="claude-staging-") as root:
        store=PublicMemory(root,issuer,secrets.token_hex(32),max_users="25")
        import uvicorn
        uvicorn.run(app_for(issuer,resource,client,store),host="0.0.0.0",
                    port=int(os.getenv("PORT","10000")),access_log=False)

if __name__=="__main__":
    main()
