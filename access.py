"""Server-side credential-derived RBAC for the Smart Memory HTTP/MCP boundary."""
from __future__ import annotations
import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

NS_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
READ = frozenset({"query", "search", "context", "list", "history"})
WRITE = frozenset({"remember", "update", "delete"})
ROLE_ACTIONS = {
    "owner": READ | WRITE,
    "editor": READ | {"remember", "update"},
    "viewer": READ,
}

class Unauthorized(Exception):
    pass

class Forbidden(Exception):
    pass

def validate_namespace(value):
    if not isinstance(value, str) or not NS_RE.fullmatch(value):
        raise ValueError("Invalid namespace")
    return value

@dataclass(frozen=True)
class Principal:
    subject: str
    role: str
    namespaces: frozenset
    cloud_allowed: bool = False

    def can(self, action, ns):
        return (action in ROLE_ACTIONS[self.role] and
                ("*" in self.namespaces or ns in self.namespaces))

    def require(self, action, ns):
        validate_namespace(ns)
        if not self.can(action, ns):
            raise Forbidden("Permission denied")

    @property
    def global_owner(self):
        return self.role == "owner" and "*" in self.namespaces

class AccessPolicy:
    """Credential mapping comes only from the administrator's private config."""
    def __init__(self, records, legacy_token=""):
        self.records = tuple(records)
        if legacy_token:
            # Preserve existing owner client token; no cloud access by default.
            digest = hashlib.sha256(legacy_token.encode()).hexdigest()
            if any(existing == digest for existing, _ in self.records):
                raise ValueError("Duplicate token in access configuration")
            self.records += ((digest, Principal("legacy-owner", "owner", frozenset({"*"}), True)),)
        if not self.records:
            raise ValueError("Configure SMEM_AUTH_TOKEN or SMEM_RBAC_FILE before starting HTTP server")

    @classmethod
    def from_env(cls, legacy_token=""):
        path = os.environ.get("SMEM_RBAC_FILE", "").strip()
        records = []
        if path:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("principals"), list):
                raise ValueError("Invalid RBAC config")
            seen = set()
            for row in data["principals"]:
                if not isinstance(row, dict):
                    raise ValueError("Invalid RBAC principal")
                subject, role, namespaces = row.get("subject"), row.get("role"), row.get("namespaces")
                digest = row.get("token_sha256", "")
                cloud = row.get("cloud_allowed", False)
                if (not isinstance(subject, str) or not subject.strip() or role not in ROLE_ACTIONS
                        or not isinstance(namespaces, list) or not namespaces
                        or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                        or digest in seen or not isinstance(cloud, bool)):
                    raise ValueError("Invalid RBAC principal")
                for ns in namespaces:
                    if ns == "*" and role == "owner":
                        continue
                    validate_namespace(ns)
                seen.add(digest)
                records.append((digest, Principal(subject, role, frozenset(namespaces), cloud)))
        return cls(records, legacy_token)

    def authenticate(self, headers):
        auth = headers.get("Authorization", "")
        xkey = headers.get("X-API-Key", "")
        if auth and (not auth.startswith("Bearer ") or not auth[7:]):
            raise Unauthorized("Unauthorized")
        bearer = auth[7:] if auth else ""
        if bearer and xkey and not hmac.compare_digest(bearer.encode(), xkey.encode()):
            raise Unauthorized("Conflicting credentials")
        token = bearer or xkey
        if not token or len(token) > 4096:
            raise Unauthorized("Unauthorized")
        digest = hashlib.sha256(token.encode()).hexdigest()
        principal = None
        for expected, candidate in self.records:
            if hmac.compare_digest(digest, expected):
                principal = candidate
        if principal is None:
            raise Unauthorized("Unauthorized")
        return principal
