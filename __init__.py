"""smem — Local-first encrypted AI memory library (FTS5 + Time-Travel + MCP + OpenAPI)."""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional, Tuple

from ._engine import MCP_TOOLS, VERSION, SmartMemoryEngine

__all__ = ["Memory", "SmartMemoryEngine", "Brain", "MCP_TOOLS", "VERSION", "get_tool_definitions"]


def _resolve_paths(
    db_path: Optional[str] = None,
    key_file: Optional[str] = None,
    env_file: Optional[str] = None,
) -> Tuple[str, str, str]:
    env_db = os.environ.get("SMEM_DB", "").strip()
    if db_path:
        db = os.path.abspath(os.path.expanduser(db_path))
        db_dir = os.path.dirname(db)
        kf = os.path.abspath(os.path.expanduser(key_file)) if key_file else os.path.join(db_dir, ".memory_key")
        ef = os.path.abspath(os.path.expanduser(env_file)) if env_file else ""
        return db, kf, ef

    if env_db:
        db = os.path.abspath(os.path.expanduser(env_db))
        db_dir = os.path.dirname(db)
    else:
        legacy_dir = os.path.expanduser("~/smart-memory")
        legacy_db = os.path.join(legacy_dir, "smart_memory_v5.db")
        if os.path.exists(legacy_db):
            db_dir = legacy_dir
            db = legacy_db
        else:
            db_dir = os.path.expanduser("~/.smem")
            db = os.path.join(db_dir, "smart_memory.db")

    os.makedirs(db_dir, exist_ok=True)
    kf = os.path.abspath(os.path.expanduser(key_file)) if key_file else os.path.join(db_dir, ".memory_key")
    ef = os.path.abspath(os.path.expanduser(env_file)) if env_file is not None else os.path.join(db_dir, ".env")
    return db, kf, ef


def get_tool_definitions(style: str = "openai_chat") -> List[Dict[str, Any]]:
    """Return tool schemas for openai_chat, openai_responses, mcp, or anthropic."""
    s = style.lower().strip()
    if s == "mcp":
        return list(MCP_TOOLS)
    if s == "anthropic":
        return [
            {"name": t["name"], "description": t["description"], "input_schema": t["inputSchema"]}
            for t in MCP_TOOLS
        ]
    if s == "openai_responses":
        return [
            {
                "type": "function",
                "name": t["name"],
                "description": t["description"],
                "parameters": t["inputSchema"],
            }
            for t in MCP_TOOLS
        ]
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["inputSchema"],
            },
        }
        for t in MCP_TOOLS
    ]


class Memory(SmartMemoryEngine):
    """Connector-ready Python library wrapper around SmartMemoryEngine."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        key_file: Optional[str] = None,
        env_file: Optional[str] = None,
        auto_memory: bool = False,
        provider: str = "",
        secret: str = "",
        auto_migrate: bool = False,
        trace_fn: Any = None,
    ) -> None:
        db, kf, ef = _resolve_paths(db_path, key_file, env_file)
        super().__init__(
            db_path=db,
            key_file=kf,
            env_file=ef,
            auto_memory=auto_memory,
            provider=provider,
            secret=secret,
            auto_migrate=auto_migrate,
            trace_fn=trace_fn,
        )

    def get_tool_definitions(self, style: str = "openai_chat") -> List[Dict[str, Any]]:
        return get_tool_definitions(style)

    def call_tool(self, name: str, arguments: Any = None) -> Dict[str, Any]:
        """Execute any connector tool by name (accepts dict or JSON string)."""
        try:
            if isinstance(arguments, str):
                args = json.loads(arguments) if arguments.strip() else {}
            elif isinstance(arguments, dict):
                args = arguments
            else:
                args = {}

            ns = str(args.get("ns", "default"))
            if name == "memory_remember":
                mid = self.save(
                    str(args["text"]),
                    ns=ns,
                    mem_type=str(args.get("type", "fact")),
                    source="tool",
                )
                return {"id": mid, "ns": ns}
            if name == "memory_search":
                top_k = max(1, min(int(args.get("top_k", 5)), 25))
                return {"results": self.retrieve(str(args["query"]), ns=ns, top_k=top_k)}
            if name == "memory_update":
                nid = self.update(str(args["id"]), str(args["text"]), ns=ns, source="tool")
                return {"new_id": nid} if nid else {"error": "Active ID not found"}
            if name == "memory_history":
                return {"history": self.history(str(args["id"]), ns=ns)}
            if name == "memory_list":
                return self.list_namespace(ns)
            if name == "memory_delete":
                return {"deleted": self.delete(str(args["id"]), ns=ns)}
            return {"error": f"Unknown tool: {name}"}
        except Exception as exc:
            return {"error": str(exc)}

    def openapi_spec(self, base_url: str, require_auth: bool = False) -> Dict[str, Any]:
        from .server import build_openapi_spec
        return build_openapi_spec(base_url, require_auth=require_auth)


Brain = Memory
