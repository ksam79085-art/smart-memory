"""Synthetic memory-only smoke run; exposes only health, not test OAuth."""
import json
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

def main():
    if any(os.getenv(key) for key in ("SMEM_PUBLIC_MASTER_KEY","SMEM_OAUTH_ISSUER","SMEM_PUBLIC_RESOURCE",
                                     "SMEM_STORE_TOKEN","SMEM_ORIGIN_TOKEN","SMEM_SHARED_URL")):
        raise RuntimeError("Staging must be isolated from production configuration")
    subprocess.run([sys.executable,"-m","unittest","-v","test_mcp_surface","test_shared_store",
                    "test_public_queue","test_public_release"],check=True,timeout=200)
    print("Synthetic 26-tool memory MCP smoke checks passed",flush=True)
    if os.environ.get("SMEM_CLAUDE_STAGING_MODE"):
        from app.claude_staging import main as readonly_main
        readonly_main()
        return
    class Health(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path!="/health":
                self.send_error(404)
                return
            data=json.dumps({"status":"ok","environment":"synthetic-staging","smoke":"passed"}).encode()
            self.send_response(200)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(data)
        def log_message(self,*_):
            pass
    with HTTPServer(("0.0.0.0",int(os.getenv("PORT","10000"))),Health) as server:
        server.serve_forever()
if __name__=="__main__":
    main()
