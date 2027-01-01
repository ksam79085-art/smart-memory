import unittest
import httpx
from render_gateway import create_gateway

class GatewayTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests=[]
        self.status=401
        self.binding="a"*64
        self.ready_binding=self.binding
        self.token="b"*64
        def upstream(r):
            self.requests.append(r)
            if r.url.path=="/ready/shared":
                return httpx.Response(200,headers={"x-smem-store":self.ready_binding})
            return httpx.Response(self.status,headers={"content-type":"application/json",
                "www-authenticate":'Bearer resource_metadata="https://gateway.onrender.com/.well-known/oauth-protected-resource/mcp"',
                "x-smem-origin":self.token,"location":"https://elsewhere.invalid"},
                content=b'{}')
        env={"SMEM_GATEWAY_ORIGIN":"https://origin.onrender.com","SMEM_GATEWAY_TOKEN":self.token,
             "SMEM_GATEWAY_BINDING":self.binding}
        self.app=create_gateway(env,httpx.MockTransport(upstream))
        self.client=httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url="https://gateway.onrender.com")
    async def asyncTearDown(self): await self.client.aclose()
    async def test_auth_forwarded_and_secret_replaced(self):
        r=await self.client.post("/mcp",headers={"Authorization":"Bearer synthetic","X-SMEM-Origin":"untrusted"},content=b'{}')
        self.assertEqual(r.status_code,401)
        self.assertIn("resource_metadata",r.headers["www-authenticate"])
        self.assertNotIn("x-smem-origin",r.headers)
        self.assertEqual(self.requests[-1].headers["x-smem-origin"],self.token)
        self.assertEqual(self.requests[-1].headers["authorization"],"Bearer synthetic")
    async def test_modern_mcp_headers_forwarded(self):
        r=await self.client.post("/mcp",headers={"MCP-Protocol-Version":"2026-07-28",
            "Mcp-Method":"tools/call","Mcp-Name":"memory_list","Authorization":"Bearer synthetic"},
            content=b'{"jsonrpc":"2.0","id":1,"method":"tools/call"}')
        self.assertEqual(r.status_code,401)
        h=self.requests[-1].headers
        self.assertEqual(h["mcp-protocol-version"],"2026-07-28")
        self.assertEqual(h["mcp-method"],"tools/call")
        self.assertEqual(h["mcp-name"],"memory_list")
        self.assertNotIn("cookie",h)
    async def test_wrong_store_blocks(self):
        self.ready_binding="b"*64
        self.assertEqual((await self.client.post("/mcp",content=b'{}')).status_code,503)
        self.assertEqual(len(self.requests),1)
    async def test_no_internal_routes(self):
        self.assertEqual((await self.client.get("/ready/shared")).status_code,404)
        self.assertEqual(len(self.requests),0)
    async def test_no_mutation_replay(self):
        self.status=502
        self.assertEqual((await self.client.post("/mcp",content=b'{}')).status_code,502)
        self.assertEqual(len(self.requests),2)
    async def test_redirect_rejected(self):
        self.status=302
        self.assertEqual((await self.client.post("/mcp",content=b'{}')).status_code,502)
        self.assertEqual(len(self.requests),2)
    async def test_body_bounded(self):
        self.assertEqual((await self.client.post("/mcp",content=b'x'*32769)).status_code,413)
        self.assertEqual(len(self.requests),0)
    async def test_wrong_origin_rejected(self):
        with self.assertRaises(ValueError):
            create_gateway({"SMEM_GATEWAY_ORIGIN":"http://example.com","SMEM_GATEWAY_TOKEN":self.token,"SMEM_GATEWAY_BINDING":self.binding})
    async def test_health_ready(self):
        self.assertEqual((await self.client.get("/health")).json(),{"status":"ok"})
        self.assertEqual(len(self.requests),1)
