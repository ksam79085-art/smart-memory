"""Isolated staging smoke run. Exposes only health, never a test OAuth issuer."""
import json
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

from app.local_model_runtime import start_model, stop_model, ready


def main():
    if any(os.getenv(key) for key in ("SMEM_PUBLIC_MASTER_KEY", "SMEM_OAUTH_ISSUER", "SMEM_PUBLIC_RESOURCE")):
        raise RuntimeError("Staging must be isolated from production configuration")
    process, profile = start_model("compact-q4")
    if process is None:
        raise RuntimeError("Model did not become ready")
    try:
        env = dict(os.environ, SMEM_RUN_REAL_MODEL_TESTS="true", SMEM_REAL_MODEL_ALIAS=profile.alias)
        subprocess.run([sys.executable, "-m", "unittest", "-v", "test_mcp_surface","test_shared_store",
                        "test_public_release.PublicTests.test_memory_isolation",
                        "test_public_release.PublicTests.test_persistence_and_namespace_isolation",
                        "test_local_upgrade.RealModelIntegrationTests"],
                       check=True, env=env, timeout=200)
        print("Synthetic MCP and authenticated inference smoke checks passed", flush=True)

        class Health(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/health":
                    self.send_error(404)
                    return
                healthy = process.poll() is None and ready()
                data = json.dumps({"status": "ok" if healthy else "degraded",
                                   "environment":"synthetic-staging",
                                   "model":profile.alias,"smoke":"passed"}).encode()
                self.send_response(200 if healthy else 503)
                self.send_header("Content-Type","application/json")
                self.send_header("Content-Length",str(len(data)))
                self.send_header("Cache-Control","no-store")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        with HTTPServer(("0.0.0.0", int(os.getenv("PORT","10000"))),Health) as server:
            server.serve_forever()
    finally:
        stop_model(process)


if __name__ == "__main__":
    main()
