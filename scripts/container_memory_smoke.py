"""Exercise the built public image on a network-isolated runner.

Uses only generated signing keys and disposable data; imports the image's
installed app package, not the source checkout. This does not test live OAuth.
"""
import tempfile
import time
import types

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient

from app.public_auth import PublicVerifier
from app.public_memory import PublicMemory
from app.public_server import create_app, make_http_app


def main():
    issuer = "https://issuer.example/"
    resource = "https://testserver/mcp"
    client_id = "container-smoke"
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwks = types.SimpleNamespace(
        get_signing_key_from_jwt=lambda _: types.SimpleNamespace(key=private_key.public_key())
    )
    verifier = PublicVerifier(issuer, resource, client_id, jwks)

    def token(subject):
        now = int(time.time())
        return jwt.encode(
            {"iss": issuer, "aud": resource, "sub": subject, "azp": client_id,
             "iat": now, "exp": now + 180, "scope": "memory:read memory:write memory:delete"},
            private_key, algorithm="RS256",
        )

    with tempfile.TemporaryDirectory() as tmp:
        store = PublicMemory(tmp, issuer, "ab" * 32)
        app = create_app(issuer, resource, client_id, store, verifier)
        with TestClient(make_http_app(app), base_url="https://testserver") as client:
            def rpc(method, params=None, subject="alice"):
                response = client.post(
                    "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                    headers={"Accept": "application/json, text/event-stream",
                             "Authorization": "Bearer " + token(subject)},
                )
                assert response.status_code == 200, response.text
                result = response.json()["result"]
                assert not result.get("isError"), result
                return result

            def call(name, args=None, subject="alice"):
                return rpc("tools/call", {"name": name, "arguments": args or {}}, subject)

            names = {item["name"] for item in rpc("tools/list")["tools"]}
            assert len(names) == 26 and "brain_query" not in names, names
            call("memory_remember", {"ns": "container-test", "text": "synthetic value"})
            for _ in range(28):
                call("memory_list", {"ns": "container-test"})
            call("review_evidence", {"items": [{"claim": "x", "source": "fixture",
                                                "excerpt": "x", "relation": "supports"}]})
            a = call("memory_list", {"ns": "container-test"}, "alice")
            b = call("memory_list", {"ns": "container-test"}, "bob")
            assert "synthetic value" in str(a) and "synthetic value" not in str(b)
            unauthenticated = client.post(
                "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
                headers={"Accept": "application/json, text/event-stream"}
            )
            assert unauthenticated.status_code == 401
            print("Container MCP smoke: 26 tools, 31 consecutive calls, isolation, auth PASS")


if __name__ == "__main__":
    main()
