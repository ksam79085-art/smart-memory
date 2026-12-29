"""Connector HTTP server for ChatGPT Custom GPT Actions (OpenAPI 3.1) & MCP."""

from __future__ import annotations

import hmac
import json
import os
import re
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict
from urllib.parse import parse_qs, unquote, urlparse

from ._engine import VERSION, _handle_mcp


def _eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def build_openapi_spec(base_url: str, require_auth: bool = False) -> Dict[str, Any]:
    spec: Dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {
            "title": "smem Encrypted AI Memory API",
            "version": VERSION,
            "description": "Local-first encrypted memory engine with Blinded FTS5 search and Time-Travel version history.",
        },
        "servers": [{"url": base_url.rstrip("/")}],
        "paths": {
            "/v1/remember": {
                "post": {
                    "operationId": "rememberMemory",
                    "summary": "Save a durable fact or rule",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["text"],
                                    "properties": {
                                        "text": {"type": "string", "description": "Fact or rule text to store"},
                                        "ns": {"type": "string", "default": "default"},
                                        "type": {"type": "string", "enum": ["fact", "rule"], "default": "fact"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "201": {
                            "description": "Saved",
                            "content": {"application/json": {"schema": {"type": "object", "properties": {"id": {"type": "string"}}}}},
                        }
                    },
                }
            },
            "/v1/search": {
                "post": {
                    "operationId": "searchMemories",
                    "summary": "Search memories using blinded FTS5",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["query"],
                                    "properties": {
                                        "query": {"type": "string"},
                                        "ns": {"type": "string", "default": "default"},
                                        "top_k": {"type": "integer", "default": 5},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {
                        "200": {
                            "description": "Matches",
                            "content": {"application/json": {"schema": {"type": "object", "properties": {"results": {"type": "array", "items": {"type": "object"}}}}}},
                        }
                    },
                }
            },
            "/v1/context": {
                "post": {
                    "operationId": "buildContext",
                    "summary": "Get pinned rules and relevant memories for a query",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["query"],
                                    "properties": {
                                        "query": {"type": "string"},
                                        "ns": {"type": "string", "default": "default"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Context", "content": {"application/json": {"schema": {"type": "object"}}}}},
                }
            },
            "/v1/memories": {
                "get": {
                    "operationId": "listMemories",
                    "summary": "List active rules and facts in a namespace",
                    "parameters": [{"name": "ns", "in": "query", "schema": {"type": "string", "default": "default"}}],
                    "responses": {"200": {"description": "Memories", "content": {"application/json": {"schema": {"type": "object"}}}}},
                }
            },
            "/v1/memories/{id}": {
                "put": {
                    "operationId": "updateMemory",
                    "summary": "Time-travel update (keeps old version in history)",
                    "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "required": ["text"],
                                    "properties": {
                                        "text": {"type": "string"},
                                        "ns": {"type": "string", "default": "default"},
                                    },
                                }
                            }
                        },
                    },
                    "responses": {"200": {"description": "Updated", "content": {"application/json": {"schema": {"type": "object", "properties": {"new_id": {"type": "string"}}}}}}},
                },
                "delete": {
                    "operationId": "deleteMemory",
                    "summary": "Delete a memory by ID",
                    "parameters": [
                        {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "ns", "in": "query", "schema": {"type": "string", "default": "default"}},
                    ],
                    "responses": {"200": {"description": "Deleted", "content": {"application/json": {"schema": {"type": "object", "properties": {"deleted": {"type": "boolean"}}}}}}},
                },
            },
            "/v1/memories/{id}/history": {
                "get": {
                    "operationId": "memoryHistory",
                    "summary": "Get full version chain (v1 -> v2 -> ...) for a memory ID",
                    "parameters": [
                        {"name": "id", "in": "path", "required": True, "schema": {"type": "string"}},
                        {"name": "ns", "in": "query", "schema": {"type": "string", "default": "default"}},
                    ],
                    "responses": {"200": {"description": "History", "content": {"application/json": {"schema": {"type": "object", "properties": {"history": {"type": "array", "items": {"type": "object"}}}}}}}},
                }
            },
        },
    }
    if require_auth:
        spec["components"] = {
            "securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer"},
            }
        }
        spec["security"] = [{"bearerAuth": []}]
    return spec


def _mcp_auth_required() -> bool:
    """Only an explicit SMEM_AUTH_REQUIRED=false opens /mcp; unset keeps the token check."""
    return os.environ.get("SMEM_AUTH_REQUIRED", "true").strip().lower() != "false"


def make_connector_handler(
    engine: Any,
    auth_token: str = "",
    public_url: str = "",
    display_url: str = "http://127.0.0.1:8765",
    quiet: bool = False,
):
    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, _fmt: str, *_args: Any) -> None:
            return

        def handle_one_request(self) -> None:
            try:
                peek = self.connection.recv(2, socket.MSG_PEEK)
                if not peek:
                    self.close_connection = True
                    return
                if peek.startswith(b"\x16\x03"):
                    if not quiet:
                        print(f"[TIP] Local server HTTP hai — bina 's' ke kholo: {display_url} (ya cloudflared/ngrok HTTPS tunnel lagao)")
                    self.close_connection = True
                    return
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, OSError):
                self.close_connection = True

        def _cors(self) -> None:
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Key, Mcp-Session-Id, MCP-Protocol-Version")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")

        def _base_url(self) -> str:
            if public_url:
                return public_url.rstrip("/")
            proto = self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip() or "http"
            host = (
                self.headers.get("X-Forwarded-Host", "").split(",")[0].strip()
                or self.headers.get("Host", "").strip()
                or urlparse(display_url).netloc
            )
            return f"{proto}://{host}".rstrip("/")

        def _json(self, code: int, data: Any) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def _auth(self) -> bool:
            if not auth_token:
                return True
            hdr = self.headers.get("Authorization", "")
            if _eq(hdr, f"Bearer {auth_token}"):
                return True
            xkey = self.headers.get("X-API-Key", "")
            return bool(xkey) and _eq(xkey, auth_token)

        def _read_json(self) -> Any:
            ln = int(self.headers.get("Content-Length") or "0")
            if ln > 1_000_000:
                raise ValueError("Payload too large")
            return json.loads(self.rfile.read(ln).decode("utf-8")) if ln > 0 else {}

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_HEAD(self) -> None:
            found = urlparse(self.path).path in ("/", "/health")
            self.send_response(200 if found else 404)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self._cors()
            self.end_headers()

        def do_GET(self) -> None:
            p = urlparse(self.path)
            qs = parse_qs(p.query)
            if p.path == "/" or p.path == "/health":
                return self._json(200, {"status": "ok", **engine.stats()})
            if p.path == "/openapi.json":
                return self._json(200, build_openapi_spec(self._base_url(), require_auth=bool(auth_token)))
            if p.path == "/mcp":
                self.send_response(405)
                self.send_header("Allow", "POST, OPTIONS")
                self._cors()
                self.end_headers()
                return
            if not self._auth():
                return self._json(401, {"error": "Unauthorized (Bearer token missing or invalid)"})
            if p.path == "/v1/namespaces":
                return self._json(200, {"namespaces": engine.list_namespaces()})
            if p.path == "/v1/memories":
                ns = (qs.get("ns") or ["default"])[0]
                inc = (qs.get("include_history") or ["0"])[0] == "1"
                return self._json(200, engine.list_namespace(ns, inc))
            m = re.match(r"^/v1/memories/([^/]+)/history$", p.path)
            if m:
                ns = (qs.get("ns") or ["default"])[0]
                return self._json(200, {"history": engine.history(unquote(m.group(1)), ns)})
            return self._json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            p = urlparse(self.path).path
            open_mcp = p == "/mcp" and not _mcp_auth_required()
            if not open_mcp and not self._auth():
                return self._json(401, {"error": "Unauthorized (Bearer token missing or invalid)"})
            try:
                body = self._read_json()
            except Exception as exc:
                return self._json(400, {"error": f"Invalid JSON: {exc}"})
            if p == "/mcp":
                if isinstance(body, list):
                    reps = [r for r in (_handle_mcp(engine, i) for i in body) if r is not None]
                    return self._json(200, reps)
                rep = _handle_mcp(engine, body)
                if rep is None:
                    self.send_response(202)
                    self._cors()
                    self.end_headers()
                    return
                return self._json(200, rep)
            try:
                if p == "/v1/remember":
                    mid = engine.save(str(body.get("text", "")), str(body.get("ns", "default")), str(body.get("type", "fact")), "api")
                    return self._json(201, {"id": mid})
                if p == "/v1/search":
                    top_k = max(1, min(int(body.get("top_k", 5)), 30))
                    return self._json(200, {"results": engine.retrieve(str(body.get("query", "")), str(body.get("ns", "default")), top_k)})
                if p == "/v1/context":
                    return self._json(200, engine.build_context(str(body.get("query", "")), str(body.get("ns", "default"))))
                return self._json(404, {"error": "Not found"})
            except Exception as exc:
                return self._json(400, {"error": str(exc)})

        def do_PUT(self) -> None:
            if not self._auth():
                return self._json(401, {"error": "Unauthorized (Bearer token missing or invalid)"})
            m = re.match(r"^/v1/memories/([^/]+)$", urlparse(self.path).path)
            if not m:
                return self._json(404, {"error": "Not found"})
            try:
                body = self._read_json()
                nid = engine.update(unquote(m.group(1)), str(body.get("text", "")), str(body.get("ns", "default")), "api")
                return self._json(200, {"new_id": nid}) if nid else self._json(404, {"error": "ID not found"})
            except Exception as exc:
                return self._json(400, {"error": str(exc)})

        def do_DELETE(self) -> None:
            if not self._auth():
                return self._json(401, {"error": "Unauthorized (Bearer token missing or invalid)"})
            p = urlparse(self.path)
            m = re.match(r"^/v1/memories/([^/]+)$", p.path)
            if not m:
                return self._json(404, {"error": "Not found"})
            ns = (parse_qs(p.query).get("ns") or ["default"])[0]
            return self._json(200, {"deleted": engine.delete(unquote(m.group(1)), ns)})

    return Handler


def serve_connector(
    engine: Any,
    host: str = "127.0.0.1",
    port: int = 8765,
    auth_token: str = "",
    public_url: str = "",
) -> None:
    srv = None
    bound_port = port
    show_host = "127.0.0.1" if host == "0.0.0.0" else host
    for offset in range(11):
        cand = port + offset
        display_url = f"http://{show_host}:{cand}"
        try:
            srv = ThreadingHTTPServer(
                (host, cand),
                make_connector_handler(engine, auth_token=auth_token, public_url=public_url, display_url=display_url),
            )
            bound_port = cand
            break
        except OSError:
            continue
    if srv is None:
        raise RuntimeError(f"Ports {port}-{port + 10} sab busy hain.")

    base = public_url.rstrip("/") if public_url else f"http://{show_host}:{bound_port}"
    print(f"=== smem v{VERSION} Connector Server ===")
    print(f"Local Listen : http://{host}:{bound_port}")
    print(f"Health       : {base}/health")
    print(f"OpenAPI JSON : {base}/openapi.json   (ChatGPT Custom GPT Actions)")
    print(f"MCP Endpoint : {base}/mcp            (ChatGPT / Claude MCP Connector)")
    if auth_token:
        print(f"Bearer Token : {auth_token}")
        if not _mcp_auth_required():
            print("[!] SMEM_AUTH_REQUIRED=false: /mcp accepts requests without a token.")
    else:
        print("[!] No auth token set (only use locally; pass --require-auth before exposing via tunnel).")
    print("Stop karne ke liye Ctrl+C.\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        srv.server_close()
