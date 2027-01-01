"""Single-origin gateway. No storage or auth decisions; the protected origin verifies JWTs."""
import os
import re
import hmac
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, JSONResponse, StreamingResponse
from starlette.routing import Route

PATHS = ("/mcp", "/mcp/", "/.well-known/oauth-protected-resource/mcp",
         "/.well-known/oauth-protected-resource", "/health")
REQ_HEADERS = {"authorization", "accept", "content-type", "mcp-protocol-version",
               "origin", "mcp-session-id", "last-event-id", "mcp-method", "mcp-name"}
RESP_HEADERS = {"content-type", "www-authenticate", "retry-after", "mcp-session-id",
                "mcp-protocol-version"}

def create_gateway(environ=None, transport=None):
    env = os.environ if environ is None else environ
    origin = env.get("SMEM_GATEWAY_ORIGIN", "")
    token = env.get("SMEM_GATEWAY_TOKEN", "")
    binding = env.get("SMEM_GATEWAY_BINDING", "")
    if not re.fullmatch(r"https://[a-z0-9-]+\.onrender\.com", origin):
        raise ValueError("Fixed Render HTTPS origin required")
    if len(token) < 40 or not token.isascii() or not re.fullmatch(r"[0-9a-f]{64}", binding):
        raise ValueError("Gateway secret and store binding required")
    def fail(status):
        return Response(status_code=status, headers={"Cache-Control": "no-store"})
    async def handle(req: Request):
        path = req.url.path
        if req.url.query:
            return fail(400)
        if path not in PATHS:
            return fail(404)
        if req.method not in ("GET", "POST") or (req.method == "POST" and path not in ("/mcp", "/mcp/")):
            return fail(405)
        body = None
        if req.method == "POST":
            chunks = bytearray()
            async for chunk in req.stream():
                chunks.extend(chunk)
                if len(chunks) > 32768:
                    return fail(413)
            if not chunks:
                return fail(400)
            body = bytes(chunks)
        headers = {k: v for k, v in req.headers.items() if k in REQ_HEADERS}
        headers["x-smem-origin"] = token
        # No redirect, retries or alternate destination; no replay of mutations.
        client = httpx.AsyncClient(transport=transport, follow_redirects=False,
                                   timeout=httpx.Timeout(70.0, connect=15.0), trust_env=False)
        try:
            ready = await client.get(origin + "/ready/shared", headers={"x-smem-origin": token})
            if ready.status_code != 200 or not hmac.compare_digest(ready.headers.get("x-smem-store", ""), binding):
                await client.aclose()
                return fail(503)
            if path == "/health":
                await client.aclose()
                return JSONResponse({"status":"ok"}, headers={"Cache-Control":"no-store"})
            out = await client.send(client.build_request(req.method, origin + path,
                                                        headers=headers, content=body), stream=True)
            if 300 <= out.status_code < 400:
                await out.aclose()
                await client.aclose()
                return fail(502)
            safe = {k:v for k,v in out.headers.items() if k in RESP_HEADERS}
            safe["cache-control"] = "no-store"
            async def stream():
                try:
                    async for chunk in out.aiter_bytes():
                        yield chunk
                finally:
                    await out.aclose()
                    await client.aclose()
            return StreamingResponse(stream(), status_code=out.status_code, headers=safe)
        except (httpx.HTTPError, ValueError):
            await client.aclose()
            return fail(503)
    return Starlette(routes=[Route(p, handle, methods=["GET","POST"]) for p in PATHS])

def main():
    import uvicorn
    uvicorn.run(create_gateway(), host="0.0.0.0", port=int(os.getenv("PORT","10000")), access_log=False)

if __name__ == "__main__":
    main()
