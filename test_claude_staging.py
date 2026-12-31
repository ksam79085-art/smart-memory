"""Read-only Claude staging transport checks with disposable signed JWTs."""
import os
import unittest
from unittest.mock import patch
from starlette.testclient import TestClient
from test_public_release import PublicTests
from public_smem.claude_staging import app_for, config, RESOURCE, ALLOWED_KEYS

class ClaudeStageTests(unittest.TestCase):
    token, rpc, call, ok=(
        getattr(PublicTests,name) for name in ("token","rpc","call","ok"))
    def setUp(self):
        PublicTests.setUp(self)
        # Use generated RSA fixtures and a separate empty/seeded temporary DB.
        self.client=TestClient(app_for(self.issuer,self.resource,"review-client",
                                       self.store,self.verifier.jwks),base_url="https://testserver")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)

    def test_missing_and_wrong_tokens(self):
        self.assertEqual(self.rpc("tools/list").status_code,401)
        self.assertEqual(self.rpc("tools/list",token=self.token(scope="openid profile email memory:read")).status_code,200)
        for token in (self.token(aud="https://smart-brain-claude.test/mcp",scope="memory:read"),
                      self.token(azp="production-client",scope="memory:read"),
                      self.token(scope="memory:read",gty="client-credentials"),
                      self.token(scope="memory:read memory:write"),
                      self.token(scope="memory:read memory:delete"),
                      self.token(scope="memory:read unknown:permission")):
            self.assertEqual(self.rpc("tools/list",token=token).status_code,401)

    def test_read_only_scope_and_tools(self):
        token=self.token(scope="memory:read")
        self.assertEqual(self.rpc("initialize",{"protocolVersion":"2025-03-26","capabilities":{},
                         "clientInfo":{"name":"synthetic-claude","version":"test"}},token).status_code,200)
        meta=self.client.get("/.well-known/oauth-protected-resource/mcp").json()
        self.assertEqual(meta["resource"],self.resource)
        self.assertEqual(meta["scopes_supported"],["memory:read"])
        tools=self.rpc("tools/list",token=token).json()["result"]["tools"]
        names={t["name"] for t in tools}
        self.assertIn("memory_list",names)
        self.assertNotIn("brain_query",names)
        self.assertEqual(len(names),19,names)
        for name in ("memory_remember","memory_update","memory_delete","memory_restore",
                     "chat_import","preference_feedback","undo_change"):
            self.assertNotIn(name,names)
        self.assertEqual(self.ok("memory_list",token=token)["memories"],[])
        response=self.rpc("tools/call",{"name":"memory_remember","arguments":{"text":"denied"}},token)
        self.assertTrue(response.json().get("error") or response.json()["result"]["isError"])
        self.assertEqual(self.ok("memory_list",token=token)["memories"],[])

    def test_origin(self):
        for origin,expected in (("https://claude.ai",200),("https://untrusted.example",403),
                                ("https://chatgpt.com",403)):
            response=self.client.post("/mcp",json={"jsonrpc":"2.0","id":1,"method":"tools/list"},
                headers={"Origin":origin,"Authorization":"Bearer "+self.token(scope="memory:read"),
                         "Accept":"application/json, text/event-stream"})
            self.assertEqual(response.status_code,expected,response.text)
        self.assertEqual(self.rpc("tools/list",token=self.token(scope="memory:read")).status_code,200)

    def test_configuration_guards(self):
        safe={"SMEM_CLAUDE_STAGING_MODE":"readonly","SMEM_CLAUDE_STAGING_ISSUER":"https://issuer.example/",
              "SMEM_CLAUDE_STAGING_CLIENT_ID":"stagingclient","SMEM_CLAUDE_STAGING_RESOURCE":RESOURCE}
        with patch.dict(os.environ,safe,clear=True):
            self.assertEqual(config(),("https://issuer.example/",RESOURCE,"stagingclient"))
            with patch.dict(os.environ,{"SMEM_PUBLIC_MASTER_KEY":"not-a-real-secret"}):
                with self.assertRaises(RuntimeError): config()
            with patch.dict(os.environ,{"SMEM_CLAUDE_STAGING_RESOURCE":"https://smart-brain-claude.test/mcp"}):
                with self.assertRaises(ValueError): config()
