"""OAuth resource server verification; no caller-controlled identity."""
import asyncio
import os
from urllib.parse import urlsplit
import jwt
from mcp.server.auth.provider import AccessToken

class PublicVerifier:
    def __init__(self, issuer, audience, client_id, jwks=None):
        u = urlsplit(issuer)
        if u.scheme != "https" or not u.hostname or u.username or u.password or u.query or u.fragment:
            raise ValueError("HTTPS OAuth issuer required")
        self.issuer = issuer.rstrip("/") + "/"
        self.audience = audience
        self.client_id = client_id
        self.extra_readers = set(filter(None,(v.strip() for v in os.getenv("SMEM_APPROVED_READ_CLIENTS","").split(","))))
        if not client_id:
            raise ValueError("OAuth client ID required")
        self.jwks = jwks or jwt.PyJWKClient(self.issuer + ".well-known/jwks.json", timeout=5)

    def _verify(self, token):
        try:
            key = self.jwks.get_signing_key_from_jwt(token).key
            c = jwt.decode(token, key, algorithms=["RS256"], issuer=self.issuer,
                           audience=self.audience, options={"require": ["exp", "iat", "iss", "aud", "sub"]},
                           leeway=10)
            scopes = c.get("scope", "").split()
            sub = c["sub"]
            if not isinstance(sub, str) or not sub or len(sub) > 512:
                return None
            if c.get("gty") == "client-credentials" or sub.endswith("@clients"):
                return None
            client=c.get("azp")
            if client!=self.client_id:
                if not isinstance(client,str) or client not in self.extra_readers:
                    return None
                scopes=[s for s in scopes if s=="memory:read"]
            if "memory:read" not in scopes:
                return None
            return AccessToken(token=token, client_id=client, scopes=scopes,
                               expires_at=int(c["exp"]), subject=sub, resource=self.audience)
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError, OSError):
            return None

    async def verify_token(self, token):
        return await asyncio.to_thread(self._verify, token)
