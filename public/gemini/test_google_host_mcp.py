"""Synthetic Google/Claude client claims against the pinned beta HTTP server.

No Google or Anthropic authentication or API calls; all tokens are locally signed
with a disposable test key and all records remain in a temporary directory.
"""
import json
import tempfile
import time
import types
import unittest

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
from unittest.mock import patch

from test_public_release import PublicVerifier, PublicMemory, create_app, make_http_app
from public_smem import SmartMemoryEngine

GOOGLE = "synthetic-google-antigravity-client"
CLAUDE = "synthetic-claude-client"
PRIMARY = "synthetic-private-review-client"
FULL = "memory:read memory:write memory:delete"


class GoogleHostInterop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.issuer = "https://issuer.example/"
        self.resource = "https://testserver/mcp"
        key = self.key

        class DisposableJWKS:
            def get_signing_key_from_jwt(self, token):
                return types.SimpleNamespace(key=key.public_key())

        verifier = PublicVerifier(self.issuer, self.resource, PRIMARY,
                                  DisposableJWKS(), client_ids=[GOOGLE, CLAUDE])
        store = PublicMemory(self.tmp.name, self.issuer, "bf" * 32)
        app = create_app(self.issuer, self.resource, PRIMARY, store, verifier,
                         client_ids=[GOOGLE, CLAUDE])
        self.client = TestClient(make_http_app(app), base_url="https://testserver")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        provider = patch.object(SmartMemoryEngine, "_http_post_json",
                                 side_effect=AssertionError("External model called"))
        provider.start()
        self.addCleanup(provider.stop)

    def token(self, client=GOOGLE, subject="synthetic-alice", scope=FULL, **extra):
        now = int(time.time())
        claims = {"iss": self.issuer, "aud": self.resource, "sub": subject,
                  "iat": now, "exp": now + 120, "azp": client, "scope": scope}
        claims.update(extra)
        return jwt.encode(claims, self.key, algorithm="RS256")

    def rpc(self, method, params=None, token=None, origin=None):
        headers = {"Accept": "application/json, text/event-stream"}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        if origin is not None:
            headers["Origin"] = origin
        return self.client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}
        })

    def result(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["result"]

    def call(self, name, args, token):
        return self.result(self.rpc("tools/call", {"name": name, "arguments": args}, token))

    def ok(self, name, args, token):
        result = self.call(name, args, token)
        self.assertFalse(result.get("isError"), result)
        return result.get("structuredContent") or json.loads(result["content"][0]["text"])

    def test_signed_google_client_initializes_and_discovers_26_tools(self):
        metadata = self.client.get("/.well-known/oauth-protected-resource/mcp").json()
        self.assertEqual(metadata["resource"], self.resource)
        self.assertEqual(set(metadata["scopes_supported"]), set(FULL.split()))
        token = self.token()
        initialized = self.result(self.rpc("initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "synthetic-google-antigravity", "version": "test"}
        }, token))
        self.assertIn("serverInfo", initialized)
        names = {t["name"] for t in self.result(self.rpc("tools/list", token=token))["tools"]}
        self.assertEqual(len(names), 26)
        self.assertIn("memory_list", names)
        self.assertNotIn("brain_query", names)
        print("Synthetic signed Google identity: initialized and 26 tools discovered.")

    def test_cross_client_same_subject_shares_synthetic_records_and_different_subject_isolated(self):
        google = self.token(client=GOOGLE)
        claude = self.token(client=CLAUDE)
        bob = self.token(client=GOOGLE, subject="synthetic-bob")
        ns = "google-claude-interop"
        created = self.ok("memory_remember", {"ns": ns, "text": "Synthetic Maple",
                                               "details": {"key": "fixture.project"}}, claude)["id"]
        match = self.ok("memory_search", {"ns": ns, "query": "Maple"}, google)
        self.assertEqual(match["memories"][0]["id"], created)
        updated = self.ok("memory_update", {"ns": ns, "id": created,
                                             "text": "Synthetic Maple-Test"}, google)["id"]
        self.assertEqual(len(self.ok("memory_history", {"ns": ns, "id": updated}, claude)["history"]), 2)
        self.assertEqual(self.ok("memory_list", {"ns": ns}, bob)["total"], 0)
        self.assertEqual(self.ok("memory_history", {"ns": ns, "id": updated}, bob)["history"], [])
        preview = self.ok("memory_delete", {"ns": ns, "id": updated, "preview": True}, google)
        self.assertTrue(self.ok("memory_delete", {"ns": ns, "id": updated,
                    "expected_current_id": preview["current_id"]}, google)["deleted"])
        self.assertEqual(self.ok("memory_list", {"ns": ns}, claude)["total"], 0)
        print("Synthetic Claude/Google shared subject save/search/update/history/delete: PASS; distinct user isolation: PASS.")

    def test_fails_closed_for_wrong_client_audience_machine_and_readonly_write(self):
        self.assertEqual(self.rpc("tools/list").status_code, 401)
        self.assertEqual(self.rpc("tools/list", token=self.token(client="unlisted")).status_code, 401)
        self.assertEqual(self.rpc("tools/list", token=self.token(aud="https://other.example/mcp")).status_code, 401)
        self.assertEqual(self.rpc("tools/list", token=self.token(gty="client-credentials")).status_code, 401)
        reader = self.token(scope="memory:read")
        ns = "google-read-only"
        self.assertTrue(self.call("memory_remember", {"ns": ns, "text": "Must not persist"}, reader)["isError"])
        self.assertEqual(self.ok("memory_list", {"ns": ns}, reader)["total"], 0)
        print("Unauthenticated, unlisted, wrong-audience and machine token requests: denied; read-only mutation: denied.")

    def test_explicit_unapproved_google_browser_origins_remain_rejected(self):
        token = self.token()
        for origin in ("https://gemini.google.com", "https://antigravity.google", "https://antigravity.google.com"):
            response = self.rpc("tools/list", token=token, origin=origin)
            # This verifies the existing allowlist when a browser sends Origin.
            # It does not assert which headers the real Google service sends.
            self.assertEqual(response.status_code, 403, (origin, response.status_code))
        self.assertEqual(self.rpc("tools/list", token=token).status_code, 200)
        print("Explicit unapproved Google browser Origins: denied; server-to-server request without Origin: PASS.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
