"""CLI entry points: smem, smem-serve, smem-mcp."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from typing import Optional

from . import Memory, get_tool_definitions
from ._engine import run_mcp_stdio
from .server import build_openapi_spec, serve_connector


def _resolve_token(raw_token: str, require_auth: bool) -> str:
    if raw_token:
        return raw_token.strip()
    env_tok = os.environ.get("SMEM_AUTH_TOKEN", "").strip()
    if env_tok:
        return env_tok
    if require_auth:
        tok = secrets.token_urlsafe(24)
        print("[INFO] Temporary Bearer token generate hua (permanent rakhne ke liye SMEM_AUTH_TOKEN .env mein daalein).")
        return tok
    return ""


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(prog="smem", description="Local-first encrypted AI memory library CLI")
    parser.add_argument("--db", default=None, help="Optional custom SQLite DB path")
    sub = parser.add_subparsers(dest="cmd")

    sub.add_parser("doctor", help="Show DB path, stats, and encryption status")
    sub.add_parser("token", help="Generate a random Bearer token")

    p_rem = sub.add_parser("remember", help="Save a fact or rule")
    p_rem.add_argument("text", nargs="+")
    p_rem.add_argument("--ns", default="default")
    p_rem.add_argument("--type", choices=["fact", "rule"], default="fact")

    p_sr = sub.add_parser("search", help="Search memories using blinded FTS5")
    p_sr.add_argument("query", nargs="+")
    p_sr.add_argument("--ns", default="default")
    p_sr.add_argument("--top-k", type=int, default=5)

    p_ls = sub.add_parser("list", help="List memories in a namespace")
    p_ls.add_argument("--ns", default="default")
    p_ls.add_argument("--history", action="store_true")

    p_up = sub.add_parser("update", help="Time-travel update a memory ID")
    p_up.add_argument("id")
    p_up.add_argument("text", nargs="+")
    p_up.add_argument("--ns", default="default")

    p_hx = sub.add_parser("history", help="Show full v1 -> v2 chain for a memory ID")
    p_hx.add_argument("id")
    p_hx.add_argument("--ns", default="default")

    p_dl = sub.add_parser("del", help="Delete a memory ID")
    p_dl.add_argument("id")
    p_dl.add_argument("--ns", default="default")

    p_tl = sub.add_parser("tools", help="Print JSON tool schemas for OpenAI / MCP / Anthropic")
    p_tl.add_argument("--style", choices=["openai_chat", "openai_responses", "mcp", "anthropic"], default="openai_chat")

    p_oa = sub.add_parser("openapi", help="Print OpenAPI 3.1 JSON for ChatGPT Custom GPT Actions")
    p_oa.add_argument("--url", default="https://YOUR-TUNNEL-URL")
    p_oa.add_argument("--auth", action="store_true")

    p_sv = sub.add_parser("serve", help="Start HTTP / OpenAPI / MCP connector server")
    p_sv.add_argument("--host", default="127.0.0.1")
    p_sv.add_argument("--port", type=int, default=8765)
    p_sv.add_argument("--token", default="")
    p_sv.add_argument("--public-url", default="")
    p_sv.add_argument("--require-auth", action="store_true")

    sub.add_parser("mcp", help="Run MCP stdio server (Claude / Cursor / VS Code)")

    args = parser.parse_args(argv)
    cmd = args.cmd or "doctor"

    if cmd == "token":
        print(secrets.token_urlsafe(24))
        return
    if cmd == "tools":
        print(json.dumps(get_tool_definitions(args.style), indent=2, ensure_ascii=False))
        return
    if cmd == "openapi":
        print(json.dumps(build_openapi_spec(args.url, require_auth=args.auth), indent=2, ensure_ascii=False))
        return

    if cmd == "mcp":
        run_mcp_stdio(Memory(db_path=args.db))
        return

    with Memory(db_path=args.db) as mem:
        if cmd == "doctor":
            print(json.dumps(mem.stats(), indent=2, ensure_ascii=False))
        elif cmd == "remember":
            print(json.dumps({"id": mem.save(" ".join(args.text), ns=args.ns, mem_type=args.type, source="cli")}))
        elif cmd == "search":
            print(json.dumps({"results": mem.retrieve(" ".join(args.query), ns=args.ns, top_k=args.top_k)}, indent=2, ensure_ascii=False))
        elif cmd == "list":
            print(json.dumps(mem.list_namespace(args.ns, include_history=args.history), indent=2, ensure_ascii=False))
        elif cmd == "update":
            nid = mem.update(args.id, " ".join(args.text), ns=args.ns, source="cli")
            print(json.dumps({"new_id": nid} if nid else {"error": "Active ID not found"}))
        elif cmd == "history":
            print(json.dumps({"history": mem.history(args.id, ns=args.ns)}, indent=2, ensure_ascii=False))
        elif cmd == "del":
            print(json.dumps({"deleted": mem.delete(args.id, ns=args.ns)}))
        elif cmd == "serve":
            tok = _resolve_token(args.token, args.require_auth)
            serve_connector(mem, host=args.host, port=args.port, auth_token=tok, public_url=args.public_url)


def main_serve() -> None:
    main(["serve", *sys.argv[1:]])


def main_mcp() -> None:
    main(["mcp", *sys.argv[1:]])
