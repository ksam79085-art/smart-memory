#!/usr/bin/env python3
"""Smart Memory Engine v5.1 — Foolproof Single-File Brain (CLI + UI + REST + MCP)."""

from __future__ import annotations

import base64
import difflib
import getpass
import hashlib
import hmac
import json
import math
import os
import queue
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

try:
    from cryptography.fernet import Fernet  # type: ignore
    HAS_FERNET = True
except ImportError:
    Fernet = None  # type: ignore
    HAS_FERNET = False

VERSION = "5.1.0"
FTS_VERSION = "5.1"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(BASE_DIR, "smart_memory_v5.db")
DEFAULT_KEY_FILE = os.path.join(BASE_DIR, ".memory_key")
DEFAULT_ENV_FILE = os.path.join(BASE_DIR, ".env")

DEFAULT_RULES = [
    "Sirf Python use karo, no paid APIs",
    "Always keep answers concise",
]

VALID_COMMANDS = (
    "/save", "/rule", "/update", "/history", "/del", "/ns", "/mem",
    "/search", "/auto", "/voice", "/provider", "/stats", "/logs",
    "/export", "/import", "/setup", "/help", "/exit",
)

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or", "tell",
    "that", "the", "to", "was", "what", "when", "where", "which", "who", "you",
    "your", "aur", "bhi", "hai", "hain", "ho", "hoon", "hu", "hun", "ka", "ke",
    "ki", "ko", "kya", "main", "mein", "mera", "mere", "meri", "mujh", "mujhe",
    "nahi", "par", "raha", "rahe", "rahi", "rha", "rhe", "rhi", "se", "tera",
    "tere", "teri", "tha", "the", "thi", "to", "tu", "tum", "tumhara", "aap",
    "aapka", "ye", "yeh", "wo", "woh", "ab",
}

HINGLISH_ALIASES = {
    "naam": "name", "nam": "name", "rehta": "live", "rehti": "live",
    "rahta": "live", "rahti": "live", "rehte": "live", "kaam": "work",
    "kam": "work", "pasand": "like", "shehar": "city", "shahar": "city",
    "shehr": "city", "umar": "age", "umr": "age", "bhasha": "language",
    "mobile": "phone", "dost": "friend", "frnd": "friend", "ghar": "home",
    "building": "build", "built": "build", "banaya": "build", "banata": "build",
    "bana": "build", "bna": "build", "ban": "build",
}


def _write_private_file(path: str, text: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        raise


def _ensure_gitignore(directory: str = BASE_DIR) -> None:
    path = os.path.join(directory, ".gitignore")
    required = [
        ".env", ".memory_key", "*.db", "*.db-wal", "*.db-shm",
        "smem_backup_*.json", "__pycache__/", "*.bak",
    ]
    existing_lines: List[str] = []
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                existing_lines = [ln.strip() for ln in fh.read().splitlines()]
        except OSError:
            return
    missing = [r for r in required if r not in existing_lines]
    if missing:
        content = "\n".join(existing_lines + missing).strip() + "\n"
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
        except OSError:
            pass


def load_dotenv(path: str = DEFAULT_ENV_FILE) -> None:
    if not path or not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip()
                if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                    v = v[1:-1]
                if k and (k not in os.environ or not os.environ[k].strip()):
                    os.environ[k] = v
    except OSError:
        pass


def _update_dotenv(updates: Dict[str, str], path: str = DEFAULT_ENV_FILE) -> None:
    lines: List[str] = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    seen = set()
    out: List[str] = []
    for raw in lines:
        stripped = raw.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.replace("export ", "", 1).split("=", 1)[0].strip()
            if k in updates:
                out.append(f'{k}="{updates[k]}"')
                seen.add(k)
                os.environ[k] = updates[k]
                continue
        out.append(raw)
    for k, v in updates.items():
        if k not in seen:
            out.append(f'{k}="{v}"')
            os.environ[k] = v
    _write_private_file(path, "\n".join(out).strip() + "\n")
    _ensure_gitignore(os.path.dirname(os.path.abspath(path)))


def _friendly_error(exc: Exception, provider: str, model: str) -> str:
    msg = str(exc)
    low = msg.lower()
    if "missing" in low and ("api_key" in low or "model" in low):
        return f"{msg} ('python3 memory_engine_v5.py --setup' chala kar 10 sec mein set karo.)"
    if "http 401" in low or "http 403" in low or "api_key_invalid" in low or "invalid api key" in low:
        return "API key galat, expire ya blocked hai. '--setup' chala kar nayi key daalo."
    if "http 404" in low:
        return f"Model '{model}' nahi mila. '--setup' chala kar sahi model name set karo."
    if "http 429" in low or "quota" in low or "rate limit" in low:
        return "API rate limit / quota lag gaya hai. 15-30 second ruk kar dubara try karo."
    if "connection refused" in low or "urlopen error" in low or "timed out" in low or "name or service not known" in low:
        if provider == "ollama":
            return "Ollama server nahi mil raha. Pehle 'ollama serve' start karo ya '/provider gemini' use karo."
        return "Internet/VPN request block kar raha hai. Network ya VPN check karke dubara try karo."
    return msg


def normalize_slash_cmd(raw: str) -> str:
    """Strips accidental leading list numbering like '1. /logs' -> '/logs'."""
    s = raw.strip()
    m = re.match(r"^(?:\d+[\.\)]\s*|[-*]\s+)(/.*)$", s)
    return m.group(1).strip() if m else s


def setup_wizard(env_file: str = DEFAULT_ENV_FILE) -> None:
    print(f"=== smem v{VERSION} Quick Setup ===")
    print("1) Gemini (recommended)")
    print("2) OpenAI (ChatGPT API)")
    print("3) Ollama (local offline)")
    print("4) Offline memory only (no API needed)")
    try:
        choice = input("Choice [1-4, Enter=1]: ").strip() or "1"
    except (EOFError, KeyboardInterrupt):
        print("\nSetup cancel ho gaya.")
        return

    updates: Dict[str, str] = {}
    if choice == "1":
        print("Tip: Key paste karte waqt screen par nahi dikhegi — bas paste karke Enter dabao.")
        key = getpass.getpass("GEMINI_API_KEY (Enter = keep current): ").strip()
        model = input("GEMINI_MODEL [Enter = gemini-3.5-flash-lite]: ").strip() or "gemini-3.5-flash-lite"
        updates["SMEM_PROVIDER"] = "gemini"
        updates["GEMINI_MODEL"] = model
        if key:
            updates["GEMINI_API_KEY"] = key
    elif choice == "2":
        key = getpass.getpass("OPENAI_API_KEY (Enter = keep current): ").strip()
        model = input("OPENAI_MODEL (e.g. gpt-4o-mini): ").strip()
        updates["SMEM_PROVIDER"] = "openai"
        if key:
            updates["OPENAI_API_KEY"] = key
        if model:
            updates["OPENAI_MODEL"] = model
    elif choice == "3":
        url = input("OLLAMA_URL [Enter = http://127.0.0.1:11434]: ").strip() or "http://127.0.0.1:11434"
        model = input("OLLAMA_MODEL (e.g. qwen3.5:9b): ").strip()
        updates["SMEM_PROVIDER"] = "ollama"
        updates["OLLAMA_URL"] = url
        if model:
            updates["OLLAMA_MODEL"] = model
    else:
        _ensure_gitignore(os.path.dirname(os.path.abspath(env_file)))
        print("OK! Offline mode ready — /save, /search, /update, /history aur --ui bina API key ke chalenge.")
        return

    _update_dotenv(updates, path=env_file)
    print(f"Saved securely to {os.path.basename(env_file)} (chmod 600) + .gitignore locked.\n")


class CryptoBox:
    """Fernet (AES-128-CBC + HMAC) if installed, else HMAC-SHA256 XOR stream."""

    def __init__(self, key_file: str = DEFAULT_KEY_FILE, secret: str = "") -> None:
        raw_secret = (secret or os.environ.get("MEMORY_SECRET", "")).strip()
        seed = raw_secret.encode("utf-8") if raw_secret else self._load_or_create(key_file)
        self._enc_key = hashlib.sha256(b"sme-enc:" + seed).digest()
        self._mac_key = hashlib.sha256(b"sme-mac:" + seed).digest()
        self._idx_key = hashlib.sha256(b"sme-idx:" + seed).digest()
        self._fernet = None
        if HAS_FERNET:
            fkey = base64.urlsafe_b64encode(hashlib.sha256(b"sme-f:" + seed).digest())
            self._fernet = Fernet(fkey)
            self.mode = "Fernet-AES"
        else:
            self.mode = "XOR-HMAC-fallback"

    @staticmethod
    def _load_or_create(key_file: str) -> bytes:
        if os.path.exists(key_file):
            with open(key_file, "rb") as fh:
                data = fh.read().strip()
                if data:
                    return data
        parent = os.path.dirname(os.path.abspath(key_file))
        if parent:
            os.makedirs(parent, exist_ok=True)
        new_key = base64.urlsafe_b64encode(os.urandom(32))
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(new_key)
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            raise
        return new_key

    @staticmethod
    def _xor_stream(key: bytes, nonce: bytes, length: int) -> bytes:
        out = bytearray()
        c = 0
        while len(out) < length:
            out.extend(hashlib.sha256(key + nonce + c.to_bytes(4, "big")).digest())
            c += 1
        return bytes(out[:length])

    def blind_token(self, prefix: str, token: str, hex_len: int = 12) -> str:
        d = hmac.new(self._idx_key, f"{prefix}:{token}".encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{prefix}{d[:hex_len]}"

    def encrypt(self, text: str) -> str:
        raw = text.encode("utf-8")
        if self._fernet is not None:
            return "f1:" + self._fernet.encrypt(raw).decode("ascii")
        nonce = os.urandom(16)
        stream = self._xor_stream(self._enc_key, nonce, len(raw))
        ct = bytes(a ^ b for a, b in zip(raw, stream))
        mac = hmac.new(self._mac_key, nonce + ct, hashlib.sha256).digest()
        return "x1:" + base64.urlsafe_b64encode(nonce + mac + ct).decode("ascii")

    def decrypt(self, token: str) -> str:
        if token.startswith("f1:"):
            if self._fernet is None:
                raise RuntimeError("Install 'cryptography' to decrypt Fernet data.")
            return self._fernet.decrypt(token[3:].encode("ascii")).decode("utf-8")
        if token.startswith("x1:"):
            blob = base64.urlsafe_b64decode(token[3:].encode("ascii"))
            if len(blob) < 48:
                raise ValueError("Corrupted ciphertext.")
            nonce, mac, ct = blob[:16], blob[16:48], blob[48:]
            expected = hmac.new(self._mac_key, nonce + ct, hashlib.sha256).digest()
            if not hmac.compare_digest(mac, expected):
                raise ValueError("Integrity check failed (wrong MEMORY_SECRET?).")
            stream = self._xor_stream(self._enc_key, nonce, len(ct))
            return bytes(a ^ b for a, b in zip(ct, stream)).decode("utf-8")
        return token


def _tokenize(text: str) -> List[str]:
    words = re.findall(r"[\w]+", text.lower(), flags=re.UNICODE)
    out: List[str] = []
    for w in words:
        w = HINGLISH_ALIASES.get(w, w)
        if w not in STOPWORDS and len(w) > 1:
            out.append(w)
    return out


def _char_ngrams(tokens: List[str], n: int = 3) -> Counter:
    counts: Counter = Counter()
    for t in tokens:
        p = f"^{t}$"
        if len(p) < n:
            counts[p] += 1
        else:
            for i in range(len(p) - n + 1):
                counts[p[i : i + n]] += 1
    return counts


def _cosine_counter(a: Counter, b: Counter) -> float:
    common = set(a.keys()) & set(b.keys())
    if not common:
        return 0.0
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def _cosine_vec(a: List[float], b: List[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _extract_json(raw: str) -> Optional[Dict[str, Any]]:
    text = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if m:
        text = m.group(1)
    else:
        s, e = text.find("{"), text.rfind("}")
        if s != -1 and e > s:
            text = text[s : e + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def _sanitize_ns(ns: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", (ns or "default").strip()) or "default"


class SmartMemoryEngine:
    """Thread-safe local encrypted memory engine (FTS5 + Time-Travel + Auto-Mem)."""

    def __init__(
        self,
        db_path: str = DEFAULT_DB,
        key_file: Optional[str] = None,
        env_file: str = DEFAULT_ENV_FILE,
        auto_memory: bool = True,
        provider: str = "",
        secret: str = "",
        auto_migrate: bool = True,
        trace_fn: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ) -> None:
        if env_file:
            load_dotenv(env_file)
        self.db_path = db_path
        db_dir = os.path.dirname(os.path.abspath(self.db_path))
        os.makedirs(db_dir, exist_ok=True)
        resolved_key = key_file or os.path.join(db_dir, ".memory_key")
        self.crypto = CryptoBox(resolved_key, secret=secret)
        self.provider = (provider or os.environ.get("SMEM_PROVIDER") or "gemini").lower()
        self.gemini_model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        self.gemini_embed_model = os.environ.get("GEMINI_EMBED_MODEL", "").strip()
        self.openai_model = os.environ.get("OPENAI_MODEL", "").strip()
        self.ollama_url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
        self.ollama_model = os.environ.get("OLLAMA_MODEL", "").strip()
        self.auto_memory = auto_memory
        self.voice_enabled = False
        self.tts_bin = shutil.which("termux-tts-speak")

        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._fts_enabled = False
        self._trace_fn = trace_fn
        self._events: List[Dict[str, Any]] = []
        self._bg_logs: List[Tuple[str, Dict[str, Any]]] = []
        self._bg_queue: "queue.Queue[Optional[Tuple[str, str, str]]]" = queue.Queue()
        self._worker: Optional[threading.Thread] = None
        self._closed = False

        self._init_db(auto_migrate=auto_migrate)

    def __enter__(self) -> "SmartMemoryEngine":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None and not self._closed:
                self._worker = threading.Thread(target=self._auto_memory_worker, daemon=True)
                self._worker.start()

    def _trace(self, event: str, payload: Dict[str, Any], background: bool = False) -> None:
        entry = {"ts": int(time.time() * 1000), "event": event, "payload": payload}
        with self._lock:
            self._events.append(entry)
            if len(self._events) > 100:
                self._events = self._events[-100:]
            if background:
                self._bg_logs.append((event, payload))
                if len(self._bg_logs) > 50:
                    self._bg_logs = self._bg_logs[-50:]
        if not background and self._trace_fn is not None:
            self._trace_fn(event, payload)

    def recent_events(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._events[-limit:])

    def drain_bg_logs(self) -> List[Tuple[str, Dict[str, Any]]]:
        with self._lock:
            logs = list(self._bg_logs)
            self._bg_logs.clear()
            return logs

    def _init_db(self, auto_migrate: bool = True) -> None:
        with self._lock:
            try:
                self._conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.Error:
                pass
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    ns TEXT NOT NULL,
                    type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    embedding TEXT,
                    version INTEGER NOT NULL DEFAULT 1,
                    prev_id TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    source TEXT NOT NULL DEFAULT 'manual',
                    ts INTEGER NOT NULL,
                    updated_ts INTEGER NOT NULL
                )
                """
            )
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_mem_ns ON memories (ns, type, status)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_mem_prev ON memories (prev_id)")
            self._conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            try:
                self._conn.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(id UNINDEXED, ns UNINDEXED, tokens, tokenize='ascii')"
                )
                self._fts_enabled = True
            except sqlite3.OperationalError:
                self._fts_enabled = False
            self._conn.commit()

            already = self._conn.execute("SELECT value FROM meta WHERE key='init_v5'").fetchone()
            if not already:
                migrated = 0
                v4_candidate = os.path.join(os.path.dirname(os.path.abspath(self.db_path)), "smart_memory_v4.db")
                if auto_migrate and os.path.exists(v4_candidate) and os.path.abspath(v4_candidate) != os.path.abspath(self.db_path):
                    try:
                        res = self.migrate_v4(v4_candidate)
                        migrated = res["migrated"]
                        self._trace("hook:migrateV4", res)
                    except Exception as exc:
                        self._trace("hook:migrateError", {"err": str(exc)[:120]})
                rules_cnt = self._conn.execute("SELECT COUNT(*) AS c FROM memories WHERE type='rule'").fetchone()["c"]
                if migrated == 0 and rules_cnt == 0 and auto_migrate:
                    for r in DEFAULT_RULES:
                        self.save(r, ns="default", mem_type="rule", source="seed")
                self._conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('init_v5', '1')")
                self._conn.commit()

            fts_ver = self._conn.execute("SELECT value FROM meta WHERE key='fts_ver'").fetchone()
            if self._fts_enabled and (not fts_ver or fts_ver["value"] != FTS_VERSION):
                rebuilt = self.rebuild_fts()
                self._conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('fts_ver', ?)", (FTS_VERSION,))
                self._conn.commit()
                if rebuilt:
                    self._trace("hook:ftsReindex", {"indexed": rebuilt, "ver": FTS_VERSION})

    def rebuild_fts(self) -> int:
        if not self._fts_enabled:
            return 0
        count = 0
        with self._lock:
            self._conn.execute("DELETE FROM memories_fts")
            rows = self._conn.execute(
                "SELECT id, ns, content FROM memories WHERE type='fact' AND status='active'"
            ).fetchall()
            for r in rows:
                try:
                    plain = self.crypto.decrypt(r["content"])
                except Exception:
                    continue
                self._index_fact(r["id"], r["ns"], plain)
                count += 1
            self._conn.commit()
        return count

    def _blind_terms(self, text: str, max_words: int = 64, max_grams: int = 96) -> List[str]:
        tokens = _tokenize(text)
        words = list(dict.fromkeys(tokens))[:max_words]
        grams = list(_char_ngrams(words, 3).keys())[:max_grams]
        return [self.crypto.blind_token("w", w, 12) for w in words] + [
            self.crypto.blind_token("g", g, 10) for g in grams
        ]

    def _index_fact(self, mid: str, ns: str, text: str) -> None:
        if not self._fts_enabled:
            return
        terms = self._blind_terms(text)
        if not terms:
            return
        self._conn.execute("DELETE FROM memories_fts WHERE id = ?", (mid,))
        self._conn.execute("INSERT INTO memories_fts (id, ns, tokens) VALUES (?, ?, ?)", (mid, ns, " ".join(terms)))

    def _remove_index(self, mid: str) -> None:
        if self._fts_enabled:
            self._conn.execute("DELETE FROM memories_fts WHERE id = ?", (mid,))

    def _get_gemini_key(self) -> str:
        return os.environ.get("GEMINI_API_KEY", "").strip() or os.environ.get("GOOGLE_API_KEY", "").strip()

    def _get_openai_key(self) -> str:
        return os.environ.get("OPENAI_API_KEY", "").strip()

    def has_active_key(self) -> bool:
        if self.provider == "openai":
            return bool(self._get_openai_key() and self.openai_model)
        if self.provider == "ollama":
            return bool(self.ollama_model)
        return bool(self._get_gemini_key())

    def _http_post_json(self, url: str, body: Dict[str, Any], headers: Dict[str, str], timeout: int = 35) -> Dict[str, Any]:
        req = urllib.request.Request(
            url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", **headers},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {err.code}: {detail[:300]}") from err

    def _embed_text(self, text: str) -> Optional[List[float]]:
        api_key = self._get_gemini_key()
        if not self.gemini_embed_model or not api_key:
            return None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.gemini_embed_model}:embedContent"
        try:
            data = self._http_post_json(url, {"content": {"parts": [{"text": text}]}}, {"x-goog-api-key": api_key}, 15)
            vals = (data.get("embedding") or {}).get("values")
            return [float(x) for x in vals] if isinstance(vals, list) and vals else None
        except Exception:
            return None

    def save(
        self,
        text: str,
        ns: str = "default",
        mem_type: str = "fact",
        source: str = "manual",
        ts_override: Optional[int] = None,
        background: bool = False,
    ) -> str:
        text = text.strip()
        if not text:
            raise ValueError("Empty memory text.")
        ns = _sanitize_ns(ns)
        mem_type = "rule" if mem_type == "rule" else "fact"
        mid = uuid.uuid4().hex[:8]
        now = int(ts_override if ts_override is not None else time.time() * 1000)
        enc = self.crypto.encrypt(text)
        emb = self._embed_text(text) if mem_type == "fact" else None
        emb_json = json.dumps(emb) if emb else None
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO memories (id, ns, type, content, embedding, version, prev_id, status, source, ts, updated_ts)
                VALUES (?, ?, ?, ?, ?, 1, NULL, 'active', ?, ?, ?)
                """,
                (mid, ns, mem_type, enc, emb_json, source, now, now),
            )
            if mem_type == "fact":
                self._index_fact(mid, ns, text)
            self._conn.commit()
        self._trace("hook:onSave", {"id": mid, "ns": ns, "type": mem_type, "src": source}, background=background)
        return mid

    def remember(self, text: str, ns: str = "default", mem_type: str = "fact", source: str = "sdk") -> str:
        return self.save(text, ns=ns, mem_type=mem_type, source=source)

    def has_exact(self, text: str, ns: str = "default", mem_type: str = "fact") -> Optional[str]:
        target = text.strip().lower()
        data = self.list_namespace(ns)
        items = data["pinnedRules"] if mem_type == "rule" else data["memories"]
        for m in items:
            if m["text"].strip().lower() == target:
                return m["id"]
        return None

    def update(self, old_id: str, text: str, ns: str = "default", source: str = "manual", background: bool = False) -> Optional[str]:
        text = text.strip()
        if not text:
            raise ValueError("Empty memory text.")
        ns = _sanitize_ns(ns)
        now = int(time.time() * 1000)
        enc = self.crypto.encrypt(text)
        emb = self._embed_text(text)
        emb_json = json.dumps(emb) if emb else None
        with self._lock:
            old = self._conn.execute(
                "SELECT id, version, type FROM memories WHERE id = ? AND ns = ? AND status = 'active'",
                (old_id, ns),
            ).fetchone()
            if not old:
                return None
            new_id = uuid.uuid4().hex[:8]
            new_ver = int(old["version"]) + 1
            mtype = old["type"]
            self._conn.execute("UPDATE memories SET status = 'superseded', updated_ts = ? WHERE id = ?", (now, old_id))
            self._remove_index(old_id)
            self._conn.execute(
                """
                INSERT INTO memories (id, ns, type, content, embedding, version, prev_id, status, source, ts, updated_ts)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
                """,
                (new_id, ns, mtype, enc, emb_json, new_ver, old_id, source, now, now),
            )
            if mtype == "fact":
                self._index_fact(new_id, ns, text)
            self._conn.commit()
        self._trace("hook:onUpdate", {"old": old_id, "new": new_id, "v": new_ver, "ns": ns}, background=background)
        return new_id

    def delete(self, mid: str, ns: str = "default") -> bool:
        ns = _sanitize_ns(ns)
        with self._lock:
            self._remove_index(mid)
            cur = self._conn.execute("DELETE FROM memories WHERE id = ? AND ns = ?", (mid, ns))
            self._conn.commit()
            ok = cur.rowcount > 0
        if ok:
            self._trace("hook:onDelete", {"id": mid, "ns": ns})
        return ok

    def forget(self, mid: str, ns: str = "default") -> bool:
        return self.delete(mid, ns=ns)

    def history(self, mid: str, ns: str = "default") -> List[Dict[str, Any]]:
        ns = _sanitize_ns(ns)
        with self._lock:
            if not self._conn.execute("SELECT 1 FROM memories WHERE id=? AND ns=?", (mid, ns)).fetchone():
                return []
            cur_id = mid
            seen = {cur_id}
            while True:
                nxt = self._conn.execute(
                    "SELECT id FROM memories WHERE prev_id=? AND ns=? ORDER BY version DESC LIMIT 1", (cur_id, ns)
                ).fetchone()
                if not nxt or nxt["id"] in seen:
                    break
                cur_id = nxt["id"]
                seen.add(cur_id)
            chain: List[Dict[str, Any]] = []
            visited = set()
            while cur_id and cur_id not in visited:
                visited.add(cur_id)
                r = self._conn.execute(
                    "SELECT id, type, content, version, prev_id, status, source, ts, updated_ts FROM memories WHERE id=? AND ns=?",
                    (cur_id, ns),
                ).fetchone()
                if not r:
                    break
                try:
                    plain = self.crypto.decrypt(r["content"])
                except Exception as exc:
                    plain = f"[decrypt-error: {exc}]"
                chain.append({
                    "id": r["id"], "type": r["type"], "text": plain, "version": r["version"],
                    "prev_id": r["prev_id"], "status": r["status"], "source": r["source"],
                    "ts": r["ts"], "updated_ts": r["updated_ts"],
                })
                cur_id = r["prev_id"]
        chain.reverse()
        return chain

    def list_namespaces(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT ns,
                    SUM(CASE WHEN status='active' AND type='fact' THEN 1 ELSE 0 END) AS facts,
                    SUM(CASE WHEN status='active' AND type='rule' THEN 1 ELSE 0 END) AS rules,
                    SUM(CASE WHEN status='superseded' THEN 1 ELSE 0 END) AS superseded
                FROM memories GROUP BY ns ORDER BY ns ASC
                """
            ).fetchall()
        out = [dict(r) for r in rows]
        if not any(x["ns"] == "default" for x in out):
            out.insert(0, {"ns": "default", "facts": 0, "rules": 0, "superseded": 0})
        return out

    def list_namespace(self, ns: str = "default", include_history: bool = False) -> Dict[str, List[Dict[str, Any]]]:
        ns = _sanitize_ns(ns)
        clause = "" if include_history else "AND status='active'"
        with self._lock:
            rows = self._conn.execute(
                f"SELECT id, type, content, version, prev_id, status, source, ts, updated_ts FROM memories WHERE ns=? {clause} ORDER BY updated_ts DESC",
                (ns,),
            ).fetchall()
        pinned, facts = [], []
        for r in rows:
            try:
                plain = self.crypto.decrypt(r["content"])
            except Exception as exc:
                plain = f"[decrypt-error: {exc}]"
            item = {
                "id": r["id"], "type": r["type"], "text": plain, "version": r["version"],
                "prev_id": r["prev_id"], "status": r["status"], "source": r["source"],
                "ts": r["ts"], "updated_ts": r["updated_ts"],
            }
            if r["type"] == "rule" and r["status"] == "active":
                pinned.append({"id": r["id"], "text": plain, "version": r["version"], "source": r["source"]})
            else:
                facts.append(item)
        return {"pinnedRules": pinned, "memories": facts}

    def retrieve(self, query: str, ns: str = "default", top_k: int = 5, min_score: float = 0.16, emit_trace: bool = True) -> List[Dict[str, Any]]:
        ns = _sanitize_ns(ns)
        q_tokens = _tokenize(query)
        if not q_tokens:
            if emit_trace:
                self._trace("hook:onRetrieve", {"count": 0, "ns": ns, "mode": "empty"})
            return []
        q_set, q_grams = set(q_tokens), _char_ngrams(q_tokens, 3)
        q_emb = self._embed_text(query) if self.gemini_embed_model else None
        now_ms = int(time.time() * 1000)
        bm25_map: Dict[str, float] = {}
        mode = "scan"

        with self._lock:
            rows: List[sqlite3.Row] = []
            if self._fts_enabled and not q_emb:
                blind_q = self._blind_terms(query, max_words=24, max_grams=40)
                if blind_q:
                    expr = " OR ".join(f'"{t}"' for t in blind_q)
                    try:
                        rows = self._conn.execute(
                            """
                            SELECT m.id, m.content, m.embedding, m.version, m.ts, m.updated_ts, bm25(memories_fts) AS bscore
                            FROM memories_fts JOIN memories m ON m.id = memories_fts.id
                            WHERE memories_fts MATCH ? AND m.ns=? AND m.type='fact' AND m.status='active'
                            ORDER BY bscore ASC LIMIT 40
                            """,
                            (expr, ns),
                        ).fetchall()
                        mode = "fts5-blinded"
                        for fr in rows:
                            ab = max(0.0, -float(fr["bscore"]))
                            bm25_map[fr["id"]] = ab / (1.0 + ab)
                    except sqlite3.OperationalError:
                        rows = []
            if not self._fts_enabled or q_emb:
                rows = self._conn.execute(
                    "SELECT id, content, embedding, version, ts, updated_ts FROM memories WHERE ns=? AND type='fact' AND status='active'",
                    (ns,),
                ).fetchall()
                mode = "hybrid-embed" if q_emb else "scan"

        scored = []
        for r in rows:
            try:
                plain = self.crypto.decrypt(r["content"])
            except Exception:
                continue
            d_tokens = _tokenize(plain)
            d_set = set(d_tokens)
            lex = (0.7 * (len(q_set & d_set) / len(q_set)) + 0.3 * (len(q_set & d_set) / len(q_set | d_set))) if d_set else 0.0
            ng = _cosine_counter(q_grams, _char_ngrams(d_tokens, 3))
            bscore = bm25_map.get(r["id"], 0.0)
            has_emb, emb_s = False, 0.0
            if q_emb and r["embedding"]:
                try:
                    emb_s = max(0.0, _cosine_vec(q_emb, json.loads(r["embedding"])))
                    has_emb = True
                except Exception:
                    pass
            if has_emb:
                base = 0.50 * emb_s + 0.28 * lex + 0.14 * ng + 0.08 * bscore
            elif r["id"] in bm25_map:
                base = 0.52 * lex + 0.28 * ng + 0.20 * bscore
            else:
                base = 0.65 * lex + 0.35 * ng
            if base >= min_score:
                age_d = max(0.0, (now_ms - r["updated_ts"]) / 86_400_000.0)
                scored.append({
                    "id": r["id"], "text": plain, "version": r["version"],
                    "ts": r["ts"], "score": round(base + 0.04 / (1.0 + age_d / 30.0), 4),
                })
        scored.sort(key=lambda x: x["score"], reverse=True)
        top = scored[:top_k]
        if emit_trace:
            self._trace("hook:onRetrieve", {"count": len(top), "ns": ns, "mode": mode})
        return top

    def recall(self, query: str, ns: str = "default", top_k: int = 5) -> List[Dict[str, Any]]:
        return self.retrieve(query, ns=ns, top_k=top_k)

    def build_context(self, query: str, ns: str = "default", top_k: int = 5) -> Dict[str, Any]:
        ns = _sanitize_ns(ns)
        ns_data = self.list_namespace(ns)
        relevant = self.retrieve(query, ns=ns, top_k=top_k, emit_trace=True)
        lines = [
            f"You are a helpful AI assistant connected to Smart Memory Engine v{VERSION}.",
            "Answer in the user's language (Hindi/Hinglish/English).",
            "Follow all pinned rules strictly.",
            "For personal facts about the user, ONLY rely on Retrieved Memories below. If missing, say you do not know.",
        ]
        if ns_data["pinnedRules"]:
            lines.append("\nPinned Rules:")
            lines.extend(f"- {r['text']}" for r in ns_data["pinnedRules"])
        if relevant:
            lines.append("\nRetrieved Memories:")
            lines.extend(f"- [{m['id']} v{m['version']}] {m['text']}" for m in relevant)
        return {"system_prompt": "\n".join(lines), "pinnedRules": ns_data["pinnedRules"], "memories": relevant}

    def active_model_name(self) -> str:
        if self.provider == "openai":
            return self.openai_model or "(unset OPENAI_MODEL)"
        if self.provider == "ollama":
            return self.ollama_model or "(unset OLLAMA_MODEL)"
        return self.gemini_model

    def _call_gemini(self, sys_p: str, user_t: str) -> Tuple[str, int]:
        key = self._get_gemini_key()
        if not key:
            raise RuntimeError("GEMINI_API_KEY missing in .env.")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.gemini_model}:generateContent"
        body = {"system_instruction": {"parts": [{"text": sys_p}]}, "contents": [{"role": "user", "parts": [{"text": user_t}]}]}
        t0 = time.time()
        data = self._http_post_json(url, body, {"x-goog-api-key": key}, 40)
        ms = int((time.time() - t0) * 1000)
        cands = data.get("candidates") or []
        if not cands:
            raise RuntimeError(f"Empty Gemini response: {str(data)[:200]}")
        parts = (cands[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip(), ms

    def _call_openai(self, sys_p: str, user_t: str) -> Tuple[str, int]:
        key = self._get_openai_key()
        if not key or not self.openai_model:
            raise RuntimeError("OPENAI_API_KEY or OPENAI_MODEL missing in .env.")
        body = {"model": self.openai_model, "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": user_t}]}
        t0 = time.time()
        data = self._http_post_json("https://api.openai.com/v1/chat/completions", body, {"Authorization": f"Bearer {key}"}, 40)
        ms = int((time.time() - t0) * 1000)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"Empty OpenAI response: {str(data)[:200]}")
        return ((choices[0].get("message") or {}).get("content") or "").strip(), ms

    def _call_ollama(self, sys_p: str, user_t: str) -> Tuple[str, int]:
        if not self.ollama_model:
            raise RuntimeError("OLLAMA_MODEL missing in .env.")
        body = {"model": self.ollama_model, "stream": False, "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": user_t}]}
        t0 = time.time()
        data = self._http_post_json(f"{self.ollama_url}/api/chat", body, {}, 60)
        ms = int((time.time() - t0) * 1000)
        return ((data.get("message") or {}).get("content") or "").strip(), ms

    def call_llm(self, sys_p: str, user_t: str, emit_trace: bool = True) -> str:
        try:
            if self.provider == "openai":
                reply, ms = self._call_openai(sys_p, user_t)
            elif self.provider == "ollama":
                reply, ms = self._call_ollama(sys_p, user_t)
            else:
                reply, ms = self._call_gemini(sys_p, user_t)
        except Exception as exc:
            raise RuntimeError(_friendly_error(exc, self.provider, self.active_model_name())) from exc
        if emit_trace:
            self._trace("llm_latency", {"ms": ms, "provider": self.provider, "model": self.active_model_name()})
        return reply

    def chat(self, user_text: str, ns: str = "default") -> str:
        ns = _sanitize_ns(ns)
        ctx = self.build_context(user_text, ns=ns)
        reply = self.call_llm(ctx["system_prompt"], user_text, emit_trace=True)
        if self.auto_memory and len(user_text.strip()) >= 8 and not self._closed:
            self._ensure_worker()
            self._bg_queue.put((ns, user_text, reply))
        if self.voice_enabled:
            self.speak(reply)
        return reply

    def _auto_memory_worker(self) -> None:
        ext_sys = (
            "Extract ONLY durable personal facts/preferences stated by the user (name, city, project, stack, goal). "
            "Ignore questions and chatter. If it updates/contradicts an existing memory, return action='UPDATE' with that exact id "
            "and keep unchanged details (like user's name) in the updated fact. "
            "If genuinely new, return action='SAVE'. Otherwise 'NONE'. "
            'Return strict JSON only: {"action":"NONE|SAVE|UPDATE","id":"","fact":""}'
        )
        while True:
            item = self._bg_queue.get()
            if item is None:
                self._bg_queue.task_done()
                break
            ns, user_text, _ = item
            try:
                existing = self.list_namespace(ns)["memories"]
                lines = "\n".join(f"- [{m['id']}] {m['text']}" for m in existing[:20]) or "(none)"
                raw = self.call_llm(ext_sys, f"Existing in '{ns}':\n{lines}\n\nUser:\n{user_text}", emit_trace=False)
                parsed = _extract_json(raw)
                if not parsed:
                    continue
                act = str(parsed.get("action", "NONE")).upper().strip()
                fact = str(parsed.get("fact", "")).strip()
                tid = str(parsed.get("id", "")).strip()
                if act == "SAVE" and fact and not any(m["text"].lower() == fact.lower() for m in existing):
                    mid = self.save(fact, ns=ns, mem_type="fact", source="auto", background=True)
                    self._trace("hook:autoSave", {"id": mid, "ns": ns, "fact": fact}, background=True)
                elif act == "UPDATE" and tid and fact:
                    nid = self.update(tid, fact, ns=ns, source="auto", background=True)
                    if nid:
                        self._trace("hook:autoUpdate", {"old": tid, "new": nid, "ns": ns, "fact": fact}, background=True)
            except Exception as exc:
                self._trace("hook:autoError", {"ns": ns, "err": str(exc)[:140]}, background=True)
            finally:
                self._bg_queue.task_done()

    def export_backup(self, out_path: Optional[str] = None) -> Tuple[str, int]:
        if not out_path:
            stamp = time.strftime("%Y%m%d_%H%M%S")
            out_path = os.path.join(BASE_DIR, f"smem_backup_{stamp}.json")
        records = []
        for ns_info in self.list_namespaces():
            ns = ns_info["ns"]
            data = self.list_namespace(ns, include_history=True)
            for r in data["pinnedRules"]:
                records.append({"ns": ns, "type": "rule", "text": r["text"], "ts": int(time.time() * 1000)})
            for m in data["memories"]:
                if m["status"] == "active":
                    records.append({"ns": ns, "type": m["type"], "text": m["text"], "ts": m["ts"]})
        payload = {"smem_backup": VERSION, "exported_at": int(time.time() * 1000), "records": records}
        _write_private_file(out_path, json.dumps(payload, indent=2, ensure_ascii=False))
        return out_path, len(records)

    def import_backup(self, in_path: str) -> Dict[str, int]:
        if not os.path.exists(in_path):
            raise FileNotFoundError(f"Backup file nahi mili: {in_path}")
        with open(in_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        rows = data.get("records") or []
        imported = skipped = 0
        for r in rows:
            text = str(r.get("text", "")).strip()
            if not text:
                skipped += 1
                continue
            ns = _sanitize_ns(str(r.get("ns", "default")))
            mt = "rule" if r.get("type") == "rule" else "fact"
            if self.has_exact(text, ns=ns, mem_type=mt):
                skipped += 1
                continue
            self.save(text, ns=ns, mem_type=mt, source="import", ts_override=r.get("ts"))
            imported += 1
        return {"imported": imported, "skipped": skipped}

    def migrate_v4(self, old_db: str) -> Dict[str, int]:
        migrated = skipped = errors = 0
        src = sqlite3.connect(old_db)
        src.row_factory = sqlite3.Row
        try:
            cols = {r["name"] for r in src.execute("PRAGMA table_info(memories)").fetchall()}
            if not {"ns", "type", "content", "ts"}.issubset(cols):
                raise ValueError("Invalid v4 DB schema.")
            rows = src.execute("SELECT ns, type, content, ts FROM memories ORDER BY ts ASC").fetchall()
        finally:
            src.close()
        for r in rows:
            try:
                plain = self.crypto.decrypt(r["content"]).strip()
            except Exception:
                errors += 1
                continue
            if not plain:
                skipped += 1
                continue
            ns = _sanitize_ns(r["ns"])
            mt = "rule" if r["type"] == "rule" else "fact"
            if self.has_exact(plain, ns=ns, mem_type=mt):
                skipped += 1
                continue
            self.save(plain, ns=ns, mem_type=mt, source="v4-migrate", ts_override=int(r["ts"]))
            migrated += 1
        return {"migrated": migrated, "skipped": skipped, "errors": errors}

    def stats(self) -> Dict[str, Any]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT SUM(CASE WHEN status='active' AND type='fact' THEN 1 ELSE 0 END) AS active_facts,
                       SUM(CASE WHEN status='active' AND type='rule' THEN 1 ELSE 0 END) AS rules,
                       SUM(CASE WHEN status='superseded' THEN 1 ELSE 0 END) AS superseded
                FROM memories
                """
            ).fetchone()
            ns_c = self._conn.execute("SELECT COUNT(DISTINCT ns) AS c FROM memories").fetchone()["c"]
        db_b = os.path.getsize(self.db_path) if os.path.exists(self.db_path) else 0
        return {
            "version": VERSION, "db_path": self.db_path, "db_kb": round(db_b / 1024.0, 2),
            "encryption": self.crypto.mode, "fts5": self._fts_enabled, "provider": self.provider,
            "model": self.active_model_name(), "tts_ready": bool(self.tts_bin),
            "namespaces": ns_c or 1, "active_facts": (row["active_facts"] or 0),
            "rules": (row["rules"] or 0), "superseded": (row["superseded"] or 0),
        }

    def speak(self, text: str) -> None:
        if self.tts_bin:
            try:
                subprocess.Popen([self.tts_bin, text[:400]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._worker is not None:
            self._bg_queue.put(None)
            self._worker.join(timeout=2.5)
        with self._lock:
            self._conn.close()


Brain = SmartMemoryEngine

MCP_TOOLS = [
    {"name": "memory_remember", "description": "Save a fact or rule into encrypted local namespace.",
     "inputSchema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}, "ns": {"type": "string"}, "type": {"type": "string", "enum": ["fact", "rule"]}}}},
    {"name": "memory_search", "description": "Search memories using blinded FTS5 BM25 + Hinglish hybrid ranking.",
     "inputSchema": {"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}, "ns": {"type": "string"}, "top_k": {"type": "integer"}}}},
    {"name": "memory_update", "description": "Time-travel update: keeps old version superseded and adds linked new version.",
     "inputSchema": {"type": "object", "required": ["id", "text"], "properties": {"id": {"type": "string"}, "text": {"type": "string"}, "ns": {"type": "string"}}}},
    {"name": "memory_history", "description": "Get full version chain (v1 -> v2 -> ...) for a memory ID.",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}, "ns": {"type": "string"}}}},
    {"name": "memory_list", "description": "List active rules and facts in a namespace.",
     "inputSchema": {"type": "object", "properties": {"ns": {"type": "string"}}}},
    {"name": "memory_delete", "description": "Delete a memory ID from a namespace.",
     "inputSchema": {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}, "ns": {"type": "string"}}}},
]


def _openapi_spec(base_url: str) -> Dict[str, Any]:
    return {
        "openapi": "3.1.0",
        "info": {"title": f"Smart Memory Engine v{VERSION} API", "version": VERSION},
        "servers": [{"url": base_url}],
        "paths": {
            "/v1/remember": {"post": {"operationId": "rememberMemory", "summary": "Save fact/rule",
                "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}, "ns": {"type": "string"}, "type": {"type": "string"}}}}}},
                "responses": {"201": {"description": "Created"}}}},
            "/v1/search": {"post": {"operationId": "searchMemories", "summary": "Search memories",
                "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}, "ns": {"type": "string"}, "top_k": {"type": "integer"}}}}}},
                "responses": {"200": {"description": "Matches"}}}},
            "/v1/context": {"post": {"operationId": "buildContext", "summary": "Build prompt context",
                "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["query"], "properties": {"query": {"type": "string"}, "ns": {"type": "string"}}}}}},
                "responses": {"200": {"description": "Context"}}}},
            "/v1/memories": {"get": {"operationId": "listMemories", "parameters": [{"name": "ns", "in": "query", "schema": {"type": "string"}}], "responses": {"200": {"description": "List"}}}},
            "/v1/memories/{id}": {
                "put": {"operationId": "updateMemory", "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "requestBody": {"required": True, "content": {"application/json": {"schema": {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}, "ns": {"type": "string"}}}}}},
                    "responses": {"200": {"description": "Updated"}}},
                "delete": {"operationId": "deleteMemory", "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}, {"name": "ns", "in": "query", "schema": {"type": "string"}}], "responses": {"200": {"description": "Deleted"}}},
            },
            "/v1/memories/{id}/history": {"get": {"operationId": "memoryHistory", "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "string"}}, {"name": "ns", "in": "query", "schema": {"type": "string"}}], "responses": {"200": {"description": "History"}}}},
        },
    }


def _handle_mcp(engine: SmartMemoryEngine, payload: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(payload, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    method, rid, params = payload.get("method", ""), payload.get("id"), payload.get("params") or {}
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {"protocolVersion": params.get("protocolVersion") or "2025-03-26", "capabilities": {"tools": {}}, "serverInfo": {"name": "smem", "version": VERSION}}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        name, args = str(params.get("name", "")), params.get("arguments") or {}
        ns = str(args.get("ns", "default"))
        try:
            if name == "memory_remember":
                res, err = {"id": engine.save(str(args["text"]), ns=ns, mem_type=str(args.get("type", "fact")), source="mcp")}, False
            elif name == "memory_search":
                res, err = {"results": engine.retrieve(str(args["query"]), ns=ns, top_k=max(1, min(int(args.get("top_k", 5)), 25)))}, False
            elif name == "memory_update":
                nid = engine.update(str(args["id"]), str(args["text"]), ns=ns, source="mcp")
                res, err = ({"new_id": nid}, False) if nid else ({"error": "ID not found"}, True)
            elif name == "memory_history":
                res, err = {"history": engine.history(str(args["id"]), ns=ns)}, False
            elif name == "memory_list":
                res, err = engine.list_namespace(ns), False
            elif name == "memory_delete":
                res, err = {"deleted": engine.delete(str(args["id"]), ns=ns)}, False
            else:
                res, err = {"error": f"Unknown tool: {name}"}, True
        except Exception as exc:
            res, err = {"error": str(exc)}, True
        return {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False)}], "isError": err}}
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


DASHBOARD_HTML = '<!doctype html>\n<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n<title>smem v5.1 Live Brain</title><style>\n:root{--bg:#070b14;--p:#101829;--c:#162138;--b:#253453;--t:#eaf0ff;--m:#8ea0c6;--a:#22d3ee;--ok:#10b981;}\n*{box-sizing:border-box}body{margin:0;font-family:system-ui,sans-serif;background:var(--bg);color:var(--t)}\nheader{padding:12px 16px;background:var(--p);border-bottom:1px solid var(--b);display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px;align-items:center}\n.dot{width:8px;height:8px;border-radius:50%;background:var(--ok);display:inline-block;margin-right:6px}\n.b{font-size:11px;border:1px solid var(--b);background:var(--c);padding:3px 8px;border-radius:99px;color:var(--a)}\nmain{max-width:960px;margin:0 auto;padding:14px;display:grid;gap:12px}\n.g{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}\n@media(min-width:640px){.g{grid-template-columns:repeat(4,minmax(0,1fr))}}\n.s,.pnl{background:var(--p);border:1px solid var(--b);border-radius:12px;padding:12px}\n.s .v{font-size:20px;font-weight:700;color:var(--a)}.s .k{font-size:11px;color:var(--m)}\n.row{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}\ninput,select,button{background:var(--c);color:var(--t);border:1px solid var(--b);border-radius:8px;padding:9px 10px;font-size:13px}\ninput{flex:1;min-width:140px}button{cursor:pointer;font-weight:600}\n.pri{background:var(--a);color:#041018;border-color:var(--a)}.dan{color:#ff8ea2}\n.it{background:var(--c);border:1px solid var(--b);border-radius:10px;padding:10px;margin-top:8px}\n.mt{font-size:11px;color:var(--m);margin-bottom:4px}.ac{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}\n.ac button{padding:7px 12px;font-size:12px}.msg{font-size:12px;color:var(--a);margin-top:6px;white-space:pre-wrap}\n.hx{margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--bg);border:1px solid var(--b);font-family:ui-monospace,monospace;font-size:12px;white-space:pre-wrap;color:#b8f3e4;line-height:1.45}\n.lg{font-family:ui-monospace,monospace;font-size:11px;color:#b6c6ea;padding:4px 0;border-bottom:1px solid rgba(255,255,255,.06)}\n</style></head><body>\n<header><b><span class="dot"></span>smem v5.1 Live Brain</b><div id="bd" style="display:flex;gap:6px;flex-wrap:wrap"></div></header>\n<main>\n  <section class="g" id="st"></section>\n  <section class="pnl">\n    <b>Chat with Brain</b>\n    <div class="row"><input id="ch" placeholder="Ask anything (e.g. sam kya bana rha hain?)"><button class="pri" id="cb">Send</button></div>\n    <div class="msg" id="crp"></div>\n  </section>\n  <section class="pnl">\n    <b>Save Fact or Rule</b>\n    <div class="row"><select id="ns"></select><input id="nns" placeholder="New namespace"><input id="tok" type="password" placeholder="Token (optional)"></div>\n    <div class="row"><input id="tx" placeholder="Write durable fact or rule..."><select id="tp"><option value="fact">Fact</option><option value="rule">Rule</option></select><button class="pri" id="sv">Remember</button></div>\n    <div class="msg" id="ms"></div>\n  </section>\n  <section class="pnl">\n    <b>Blinded FTS5 Search</b>\n    <div class="row"><input id="sq" placeholder="Search English / Hinglish..."><button class="pri" id="sb">Search</button><button id="cr">Clear</button></div>\n    <div id="sr"></div>\n  </section>\n  <section class="pnl"><b>Memories &amp; Rules</b><div id="ml"></div></section>\n  <section class="pnl"><b>Live Trace Stream</b><div id="lgs"></div></section>\n</main>\n<script>\nconst $=id=>document.getElementById(id);\nlet cns="default",tok=sessionStorage.getItem("st")||"";\n$("tok").value=tok;\n$("tok").onchange=()=>{tok=$("tok").value.trim();sessionStorage.setItem("st",tok);load();};\nconst el=(t,a={},x="")=>{const n=document.createElement(t);for(const[k,v]of Object.entries(a))n.setAttribute(k,v);if(x)n.textContent=x;return n;};\nasync function api(p,o={},ms=10000){\n  const h={"Content-Type":"application/json"};\n  if(tok)h["Authorization"]="Bearer "+tok;\n  const ctrl=typeof AbortController!=="undefined"?new AbortController():null;\n  const tm=ctrl?setTimeout(()=>ctrl.abort(),ms):null;\n  try{\n    const r=await fetch(p,{...o,headers:h,cache:"no-store",...(ctrl?{signal:ctrl.signal}:{})});\n    const d=await r.json().catch(()=>({}));\n    if(!r.ok)throw new Error(d.error||"HTTP "+r.status);\n    return d;\n  }catch(e){\n    if(e&&e.name==="AbortError")throw new Error("Timeout — server/Termux slow hai, dubara try karo.");\n    throw e;\n  }finally{if(tm)clearTimeout(tm);}\n}\nconst msg=x=>$("ms").textContent=x;\nfunction card(m,isR,sc){\n  const b=el("div",{class:"it"});\n  b.append(\n    el("div",{class:"mt"},"["+m.id+"] "+(isR?"RULE":"FACT")+" v"+(m.version||1)+(sc?" · score "+m.score:"")),\n    el("div",{},m.text)\n  );\n  const ac=el("div",{class:"ac"});\n  const hx=el("div",{class:"hx",style:"display:none"});\n  const u=el("button",{},"Update");\n  u.onclick=async()=>{try{const v=prompt("New text (old kept in history):",m.text);if(!v)return;await api("/v1/memories/"+encodeURIComponent(m.id),{method:"PUT",body:JSON.stringify({text:v,ns:cns})});msg("Updated -> new version saved");load();}catch(e){msg("Error: "+e.message);}};\n  const h=el("button",{},"History");\n  h.onclick=async()=>{\n    if(hx.dataset.open==="1"){hx.style.display="none";hx.dataset.open="0";h.textContent="History";return;}\n    hx.style.display="block";hx.dataset.open="1";hx.textContent="Loading history...";h.textContent="Hide";\n    try{\n      const d=await api("/v1/memories/"+encodeURIComponent(m.id)+"/history?ns="+encodeURIComponent(cns));\n      const rows=d.history||[];\n      hx.textContent=rows.length\n        ? rows.map(x=>"v"+x.version+" ["+x.id+"] ("+x.status+"): "+x.text).join("\\n")\n        : "Is card ki koi history nahi mili.";\n    }catch(e){hx.textContent="History error: "+e.message;}\n  };\n  const d=el("button",{class:"dan"},"Delete");\n  d.onclick=async()=>{try{await api("/v1/memories/"+encodeURIComponent(m.id)+"?ns="+encodeURIComponent(cns),{method:"DELETE"});msg("Deleted "+m.id);load();}catch(e){msg("Error: "+e.message);}};\n  ac.append(u,h,d);b.append(ac,hx);return b;\n}\nasync function loadLogs(){\n  try{\n    const d=await api("/v1/events");const box=$("lgs");box.replaceChildren();\n    for(const ev of (d.events||[]).slice().reverse().slice(0,12)){\n      box.append(el("div",{class:"lg"},new Date(ev.ts).toLocaleTimeString()+"  "+ev.event+"  "+JSON.stringify(ev.payload)));\n    }\n    if(!box.children.length)box.append(el("div",{class:"msg"},"No traces yet."));\n  }catch(e){}\n}\nasync function load(){\n  try{\n    const h=await api("/health");\n    $("bd").replaceChildren(el("span",{class:"b"},h.encryption),el("span",{class:"b"},h.fts5?"FTS5 Blinded":"Scan"),el("span",{class:"b"},h.provider));\n    $("st").replaceChildren(...[[h.active_facts,"Facts"],[h.rules,"Rules"],[h.superseded,"History"],[h.db_kb+" KB","DB Size"]].map(([v,k])=>{const d=el("div",{class:"s"});d.append(el("div",{class:"v"},String(v)),el("div",{class:"k"},k));return d;}));\n    const nd=await api("/v1/namespaces");const sel=$("ns"),prev=sel.value||cns;sel.replaceChildren(...nd.namespaces.map(x=>el("option",{value:x.ns},x.ns+" ("+x.facts+")")));\n    if([...sel.options].some(o=>o.value===prev))sel.value=prev;cns=sel.value||"default";\n    const md=await api("/v1/memories?ns="+encodeURIComponent(cns));const ml=$("ml");ml.replaceChildren();\n    for(const r of md.pinnedRules||[])ml.append(card(r,true,false));\n    for(const m of md.memories||[])ml.append(card(m,false,false));\n    if(!ml.children.length)ml.append(el("div",{class:"msg"},"Empty namespace."));\n    loadLogs();\n  }catch(e){msg("Error: "+e.message);}\n}\n$("ns").onchange=()=>{cns=$("ns").value;$("nns").value="";load();};\n$("sv").onclick=async()=>{try{const text=$("tx").value.trim();if(!text)return;const ns=$("nns").value.trim()||cns;const r=await api("/v1/remember",{method:"POST",body:JSON.stringify({text,ns,type:$("tp").value})});$("tx").value="";$("nns").value="";cns=ns;msg("Saved ["+r.id+"] in "+ns);load();}catch(e){msg("Error: "+e.message);}};\n$("sb").onclick=async()=>{try{const q=$("sq").value.trim();if(!q)return;const d=await api("/v1/search",{method:"POST",body:JSON.stringify({query:q,ns:cns,top_k:8})});const box=$("sr");box.replaceChildren(...(d.results||[]).map(m=>card(m,false,true)));if(!box.children.length)box.append(el("div",{class:"msg"},"No matches."));loadLogs();}catch(e){msg("Error: "+e.message);}};\n$("cb").onclick=async()=>{try{const m=$("ch").value.trim();if(!m)return;$("ch").value="";$("crp").textContent="Thinking...";const d=await api("/v1/chat",{method:"POST",body:JSON.stringify({message:m,ns:cns})},45000);$("crp").textContent="AI: "+d.reply;loadLogs();setTimeout(load,3500);}catch(e){$("crp").textContent="Error: "+e.message;}};\n$("cr").onclick=()=>{$("sq").value="";$("sr").replaceChildren();};\n$("tx").onkeydown=e=>{if(e.key==="Enter")$("sv").click();};\n$("sq").onkeydown=e=>{if(e.key==="Enter")$("sb").click();};\n$("ch").onkeydown=e=>{if(e.key==="Enter")$("cb").click();};\nload();setInterval(loadLogs,4000);\n</script></body></html>'


def make_handler(engine: SmartMemoryEngine, auth_token: str = "", display_url: str = "http://127.0.0.1:8765/", quiet: bool = False):
    class Handler(BaseHTTPRequestHandler):
        timeout = 30

        def log_message(self, _f: str, *_a: Any) -> None:
            return

        def handle_one_request(self) -> None:
            try:
                try:
                    peek = self.connection.recv(2, socket.MSG_PEEK)
                except (TimeoutError, OSError):
                    self.close_connection = True
                    return
                if not peek:
                    self.close_connection = True
                    return
                if peek.startswith(b"\x16\x03"):
                    if not quiet:
                        print(f"\n[TIP] Browser ne https:// bheja hai — bina 's' ke kholo: {display_url}")
                    self.close_connection = True
                    return
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, OSError):
                self.close_connection = True

        def _json(self, code: int, data: Any) -> None:
            b = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.end_headers()
            self.wfile.write(b)

        def _auth(self) -> bool:
            return (not auth_token) or hmac.compare_digest(self.headers.get("Authorization", ""), f"Bearer {auth_token}")

        def _body(self) -> Any:
            ln = int(self.headers.get("Content-Length") or "0")
            if ln > 1_000_000:
                raise ValueError("Payload too large")
            return json.loads(self.rfile.read(ln).decode("utf-8")) if ln > 0 else {}

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
            self.end_headers()

        def do_GET(self) -> None:
            p = urlparse(self.path)
            qs = parse_qs(p.query)
            if p.path == "/":
                b = DASHBOARD_HTML.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            if p.path == "/health":
                return self._json(200, {"status": "ok", **engine.stats()})
            if p.path == "/openapi.json":
                return self._json(200, _openapi_spec(f"http://{self.headers.get('Host') or urlparse(display_url).netloc}"))
            if not self._auth():
                return self._json(401, {"error": "Unauthorized"})
            if p.path == "/v1/namespaces":
                return self._json(200, {"namespaces": engine.list_namespaces()})
            if p.path == "/v1/memories":
                return self._json(200, engine.list_namespace((qs.get("ns") or ["default"])[0], (qs.get("include_history") or ["0"])[0] == "1"))
            if p.path == "/v1/events":
                return self._json(200, {"events": engine.recent_events()})
            m = re.match(r"^/v1/memories/([^/]+)/history$", p.path)
            if m:
                return self._json(200, {"history": engine.history(unquote(m.group(1)), (qs.get("ns") or ["default"])[0])})
            self._json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            if not self._auth():
                return self._json(401, {"error": "Unauthorized"})
            p = urlparse(self.path).path
            try:
                body = self._body()
            except Exception as exc:
                return self._json(400, {"error": f"Invalid JSON: {exc}"})
            if p == "/mcp":
                if isinstance(body, list):
                    return self._json(200, [r for r in (_handle_mcp(engine, i) for i in body) if r is not None])
                rep = _handle_mcp(engine, body)
                if rep is None:
                    self.send_response(202)
                    self.end_headers()
                    return
                return self._json(200, rep)
            try:
                if p == "/v1/remember":
                    return self._json(201, {"id": engine.save(str(body.get("text", "")), str(body.get("ns", "default")), str(body.get("type", "fact")), "api")})
                if p == "/v1/search":
                    return self._json(200, {"results": engine.retrieve(str(body.get("query", "")), str(body.get("ns", "default")), max(1, min(int(body.get("top_k", 5)), 30)))})
                if p == "/v1/context":
                    return self._json(200, engine.build_context(str(body.get("query", "")), str(body.get("ns", "default"))))
                if p == "/v1/chat":
                    return self._json(200, {"reply": engine.chat(str(body.get("message", "")), str(body.get("ns", "default")))})
                self._json(404, {"error": "Not found"})
            except Exception as exc:
                self._json(400, {"error": str(exc)})

        def do_PUT(self) -> None:
            if not self._auth():
                return self._json(401, {"error": "Unauthorized"})
            m = re.match(r"^/v1/memories/([^/]+)$", urlparse(self.path).path)
            if not m:
                return self._json(404, {"error": "Not found"})
            try:
                body = self._body()
                nid = engine.update(unquote(m.group(1)), str(body.get("text", "")), str(body.get("ns", "default")), "api")
                return self._json(200, {"new_id": nid}) if nid else self._json(404, {"error": "ID not found"})
            except Exception as exc:
                self._json(400, {"error": str(exc)})

        def do_DELETE(self) -> None:
            if not self._auth():
                return self._json(401, {"error": "Unauthorized"})
            p = urlparse(self.path)
            m = re.match(r"^/v1/memories/([^/]+)$", p.path)
            if not m:
                return self._json(404, {"error": "Not found"})
            ns = (parse_qs(p.query).get("ns") or ["default"])[0]
            self._json(200, {"deleted": engine.delete(unquote(m.group(1)), ns)})

    return Handler


def _open_browser_url(url: str) -> None:
    termux_open = shutil.which("termux-open-url")
    if termux_open:
        try:
            subprocess.Popen([termux_open, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            pass
    try:
        webbrowser.open(url)
    except Exception:
        pass


def serve_http(engine: SmartMemoryEngine, host: str = "127.0.0.1", port: int = 8765, auth_token: str = "", open_ui: bool = False) -> None:
    srv: Optional[ThreadingHTTPServer] = None
    bound_port = port
    show_host = "127.0.0.1" if host == "0.0.0.0" else host
    for offset in range(11):
        cand = port + offset
        display_url = f"http://{show_host}:{cand}/"
        try:
            srv = ThreadingHTTPServer((host, cand), make_handler(engine, auth_token=auth_token, display_url=display_url))
            bound_port = cand
            break
        except OSError:
            if offset == 0:
                print(f"[TIP] Port {port} busy hai — free port dhoondh rahe hain...")
    if srv is None:
        raise RuntimeError(f"Ports {port}-{port + 10} sab busy hain.")

    display_url = f"http://{show_host}:{bound_port}/"
    print(f"=== smem v{VERSION} UI + API + MCP Server ===")
    print(f"Dashboard : {display_url}")
    print(f"OpenAPI   : http://{show_host}:{bound_port}/openapi.json")
    print(f"MCP HTTP  : http://{show_host}:{bound_port}/mcp")
    if host == "0.0.0.0" and not auth_token:
        print("[!] WARNING: 0.0.0.0 bina --token / SMEM_AUTH_TOKEN ke public ho sakta hai.")
    print("Note: Ye server mode hai (chat browser mein milegi). Stop karne ke liye Ctrl+C.\n")
    if open_ui:
        _open_browser_url(display_url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        srv.server_close()


def run_mcp_stdio(engine: SmartMemoryEngine) -> None:
    try:
        for line in sys.stdin:
            if not line.strip():
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}) + "\n")
                sys.stdout.flush()
                continue
            rep = _handle_mcp(engine, req)
            if rep is not None:
                sys.stdout.write(json.dumps(rep, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    finally:
        engine.close()


def run_doctor(db_path: str = DEFAULT_DB) -> None:
    with SmartMemoryEngine(db_path=db_path, auto_memory=False) as e:
        st = e.stats()
        print(f"=== smem v{VERSION} Doctor ===")
        print(f"Python      : {sys.version.split()[0]}")
        print(f"SQLite FTS5 : {'OK (Blinded BM25, v' + FTS_VERSION + ')' if st['fts5'] else 'Scan Fallback'}")
        print(f"Encryption  : {st['encryption']}")
        print(f"Termux TTS  : {'Ready' if st['tts_ready'] else 'Not installed'}")
        print(f"DB          : {os.path.basename(st['db_path'])} ({st['db_kb']} KB)")
        print(f"Data        : {st['active_facts']} facts | {st['rules']} rules | {st['superseded']} old versions")
        print(f"Keys        : Gemini={'SET' if e._get_gemini_key() else 'missing'} | OpenAI={'SET' if e._get_openai_key() else 'missing'} | Ollama={'SET' if e.ollama_model else 'unset'}")
        print(f"Provider    : {st['provider']} ({st['model']})")
        print(f".gitignore  : {'OK' if os.path.exists(os.path.join(BASE_DIR, '.gitignore')) else 'missing (run --setup)'}")


def run_bench(n: int = 200) -> None:
    canary = "SECRET_CANARY_99481"
    with tempfile.TemporaryDirectory() as tmp:
        db = os.path.join(tmp, "bench.db")
        kf = os.path.join(tmp, ".memory_key")
        with SmartMemoryEngine(db_path=db, key_file=kf, env_file="", auto_memory=False, auto_migrate=False) as e:
            t0 = time.perf_counter()
            v1 = e.save(f"User's name is Sam and secret code is {canary}", ns="default")
            e.update(v1, f"User's name is Sam building smem v5 and code is {canary}", ns="default")
            for i in range(n - 1):
                e.save(f"Module {i} runs on Python SQLite local server in Noida", ns="default" if i % 2 == 0 else "work")
            w_ms = (time.perf_counter() - t0) * 1000.0
            lats = []
            for _ in range(40):
                s = time.perf_counter()
                hits = e.retrieve("mera naam kya hai", ns="default", emit_trace=False)
                lats.append((time.perf_counter() - s) * 1000.0)
            lats.sort()
            hist_ok = len(e.history(v1, "default")) == 2
            recall_ok = any("Sam" in h["text"] for h in hits)
            try:
                e._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            raw = open(db, "rb").read()
            kb = round(len(raw) / 1024.0, 2)
            print(f"=== smem v{VERSION} Benchmark ({n} memories) ===")
            print(f"Encryption     : {e.crypto.mode}")
            print(f"FTS5 Blinded   : {e._fts_enabled}")
            print(f"Search p50/p95 : {round(lats[len(lats)//2], 2)} ms / {round(lats[int(len(lats)*0.95)], 2)} ms")
            print(f"Write speed    : {round(w_ms / n, 2)} ms/memory ({kb} KB DB)")
            print(f"Hinglish Recall: {'PASS' if recall_ok else 'FAIL'}")
            print(f"Time-Travel    : {'PASS' if hist_ok else 'FAIL'}")
            print(f"Zero Plaintext : {'PASS' if canary.encode() not in raw else 'FAIL'}")


def run_selftest() -> None:
    print(f"=== smem v{VERSION} Self-Test ===")
    checks: List[Tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as tmp:
        db = os.path.join(tmp, "st.db")
        kf = os.path.join(tmp, ".memory_key")
        bak = os.path.join(tmp, "bak.json")
        with SmartMemoryEngine(db_path=db, key_file=kf, env_file="", auto_memory=False, auto_migrate=False) as e:
            # 1. Crypto tamper test
            ct = e.crypto.encrypt("namaste नमस्ते")
            tamper_ok = (e.crypto.decrypt(ct) == "namaste नमस्ते")
            if ct.startswith("x1:"):
                bad = ct[:-2] + ("AA" if not ct.endswith("AA") else "BB")
                try:
                    e.crypto.decrypt(bad)
                    tamper_ok = False
                except ValueError:
                    pass
            checks.append(("Crypto & tamper check", tamper_ok))

            # 2. Blinded FTS5 + Hinglish typo + namespace isolation
            canary = "CANARY_XYZ_5519"
            v1 = e.save(f"User name is Sam and secret {canary}", ns="default")
            e.save("Lives in Pune", ns="work")
            typo_hit = e.retrieve("sam kya bna rha hain", ns="default", emit_trace=False)
            v2 = e.update(v1, "Sam ab Smart Memory Engine v5.1 bana raha hai", ns="default")
            typo_hit2 = e.retrieve("sam kya bna rha hain", ns="default", emit_trace=False)
            iso_ok = (e.retrieve("Pune", ns="default", emit_trace=False) == [])
            raw_bytes = open(db, "rb").read()
            checks.append(("Hinglish typo + FTS5 + isolation", bool(typo_hit2) and iso_ok and (canary.encode() not in raw_bytes)))
            checks.append(("Time-Travel v1 -> v2 chain", bool(v2) and len(e.history(v1, "default")) == 2 and e.history(v1, "default")[0]["status"] == "superseded"))

            # 3. Command normalizer
            cmd_ok = (normalize_slash_cmd("1. /logs") == "/logs") and (normalize_slash_cmd("1. buy milk") == "1. buy milk")
            checks.append(("Slash prefix normalizer", cmd_ok))

            # 4. Export / Import roundtrip
            _, cnt = e.export_backup(bak)
            imp = e.import_backup(bak)
            checks.append(("Backup export/import dedup", cnt >= 2 and imp["skipped"] >= 2))

            # 5. HTTP server + TLSClientHello graceful reject
            srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(e, quiet=True))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=3) as s:
                    s.sendall(b"\x16\x03\x01\x00\x05hello")
                    _ = s.recv(16)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as resp:
                    hd = json.loads(resp.read().decode("utf-8"))
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/openapi.json", timeout=3) as resp:
                    od = json.loads(resp.read().decode("utf-8"))
                checks.append(("HTTP + TLS-mistake safety", hd.get("version") == VERSION and "/v1/search" in od.get("paths", {})))
            finally:
                srv.shutdown()
                srv.server_close()

    all_ok = True
    for name, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
        if not ok:
            all_ok = False
    print("Result:", "ALL PASS" if all_ok else "SOME FAILED")
    if not all_ok:
        sys.exit(1)


def _print_help_cli() -> None:
    print(
        "\nCommands:\n"
        "  /save <fact>            - Fact save karo (duplicate check ke saath)\n"
        "  /rule <rule>            - Permanent pinned rule jodo\n"
        "  /update <id> <text>     - Time-travel update (purana history mein safe)\n"
        "  /history <id>           - Poori v1 -> v2 timeline dekho\n"
        "  /del <id>               - Memory delete karo\n"
        "  /search <query>         - Blinded FTS5 search test karo\n"
        "  /mem                    - Current namespace ki saari memories dekho\n"
        "  /ns <name>              - Doosra namespace kholo\n"
        "  /provider <g|o|l>       - gemini | openai | ollama switch karo\n"
        "  /auto | /voice | /stats | /logs | /export | /import <file> | /setup | /exit\n"
    )


def _print_usage() -> None:
    print(f"""Smart Memory Engine v{VERSION} (Single-File Encrypted Brain)
Usage:
  python3 memory_engine_v5.py             # Interactive chat + auto-memory
  python3 memory_engine_v5.py --ui        # Live Web Dashboard + Chat + API + MCP
  python3 memory_engine_v5.py --ui --open # Dashboard start + auto-open browser
  python3 memory_engine_v5.py --setup     # Guided API key setup (.env + .gitignore)
  python3 memory_engine_v5.py --doctor    # Environment & DB health check
  python3 memory_engine_v5.py --selftest  # Run offline safety & HTTP tests
  python3 memory_engine_v5.py --bench     # Speed, recall & zero-leak benchmark
  python3 memory_engine_v5.py --reindex   # Rebuild blinded FTS5 search index
  python3 memory_engine_v5.py --export    # Backup decrypted JSON (private!)
  python3 memory_engine_v5.py --import F  # Restore memories from backup JSON
  python3 memory_engine_v5.py --mcp       # MCP stdio server
  python3 memory_engine_v5.py --version   # Show version""")


def run_cli() -> None:
    def _tr(ev: str, pl: Dict[str, Any]) -> None:
        print(f"[TRACE] {ev} | {json.dumps(pl, ensure_ascii=False)}")

    if not os.path.exists(DEFAULT_ENV_FILE) and sys.stdin.isatty():
        print("[!] Pehli baar chala rahe ho — chhota setup kar lete hain (Enter = skip).")
        setup_wizard(DEFAULT_ENV_FILE)

    eng = SmartMemoryEngine(auto_memory=True, trace_fn=_tr)
    st = eng.stats()
    ns = "default"
    print(f"=== Smart Memory Engine v{VERSION} (Foolproof Edition) ===")
    print(f"Encryption: {st['encryption']} | FTS5: {'ON' if st['fts5'] else 'SCAN'} | TTS: {'Ready' if st['tts_ready'] else 'Off'}")
    print(f"Provider: {st['provider']} ({st['model']}) | Facts: {st['active_facts']} | History: {st['superseded']}")
    if not eng.has_active_key():
        print("[!] Active provider ki API key unset hai. '/setup' chalao (ya offline /save, /search use karo).")
    print("Type /help for commands, /exit to quit.\n")
    try:
        while True:
            for ev, pl in eng.drain_bg_logs():
                _tr(ev, pl)
            try:
                raw_in = input(f"[{ns}] You: ")
            except (EOFError, KeyboardInterrupt):
                print()
                break
            u = normalize_slash_cmd(raw_in)
            if not u:
                continue
            try:
                if u == "/exit":
                    break
                if u == "/help":
                    _print_help_cli()
                elif u == "/setup":
                    setup_wizard(DEFAULT_ENV_FILE)
                    load_dotenv(DEFAULT_ENV_FILE)
                    eng.provider = (os.environ.get("SMEM_PROVIDER") or eng.provider).lower()
                    eng.gemini_model = os.environ.get("GEMINI_MODEL", eng.gemini_model).strip()
                    eng.openai_model = os.environ.get("OPENAI_MODEL", eng.openai_model).strip()
                    eng.ollama_url = os.environ.get("OLLAMA_URL", eng.ollama_url).rstrip("/")
                    eng.ollama_model = os.environ.get("OLLAMA_MODEL", eng.ollama_model).strip()
                elif u == "/stats":
                    print(json.dumps(eng.stats(), indent=2, ensure_ascii=False))
                elif u == "/mem":
                    print(json.dumps(eng.list_namespace(ns), indent=2, ensure_ascii=False))
                elif u == "/save" or u.startswith("/save "):
                    fact = u[5:].strip()
                    if not fact:
                        print("Use: /save <fact>")
                        continue
                    dup = eng.has_exact(fact, ns=ns, mem_type="fact")
                    if dup:
                        print(f"Pehle se saved hai [{dup}] (duplicate skip kiya).")
                    else:
                        print(f"Saved [{eng.save(fact, ns=ns)}]")
                elif u == "/rule" or u.startswith("/rule "):
                    rule = u[5:].strip()
                    if not rule:
                        print("Use: /rule <rule>")
                        continue
                    dup = eng.has_exact(rule, ns=ns, mem_type="rule")
                    print(f"Rule pehle se pinned hai [{dup}]" if dup else f"Rule pinned [{eng.save(rule, ns=ns, mem_type='rule')}]")
                elif u == "/update" or u.startswith("/update "):
                    parts = u[7:].strip().split(" ", 1)
                    if len(parts) == 2 and parts[1].strip():
                        nid = eng.update(parts[0], parts[1], ns=ns)
                        print(f"Updated -> [{nid}] (old kept in history)" if nid else "Active ID nahi mili. '/mem' se sahi ID dekho.")
                    else:
                        print("Use: /update <id> <new text>")
                elif u == "/history" or u.startswith("/history "):
                    hid = u[8:].strip()
                    if not hid:
                        print("Use: /history <id>")
                    else:
                        hist = eng.history(hid, ns=ns)
                        print(json.dumps(hist, indent=2, ensure_ascii=False) if hist else "Is ID ki history nahi mili.")
                elif u == "/del" or u.startswith("/del "):
                    did = u[4:].strip()
                    print(("Deleted." if eng.delete(did, ns=ns) else "ID nahi mili.") if did else "Use: /del <id>")
                elif u == "/ns" or u.startswith("/ns "):
                    new_ns = u[3:].strip()
                    if not new_ns:
                        print(f"Current namespace: {ns} | Use: /ns <name>")
                    else:
                        ns = _sanitize_ns(new_ns)
                        print(f"Switched namespace to: {ns}")
                elif u == "/search" or u.startswith("/search "):
                    q = u[7:].strip()
                    print(json.dumps(eng.retrieve(q, ns=ns), indent=2, ensure_ascii=False) if q else "Use: /search <query>")
                elif u == "/auto":
                    eng.auto_memory = not eng.auto_memory
                    print(f"Auto-memory: {'ON' if eng.auto_memory else 'OFF'}")
                elif u == "/voice":
                    if not eng.tts_bin:
                        print("Termux TTS not installed (pkg install termux-api).")
                    else:
                        eng.voice_enabled = not eng.voice_enabled
                        print(f"Voice TTS: {'ON' if eng.voice_enabled else 'OFF'}")
                elif u == "/provider" or u.startswith("/provider "):
                    pv = u[9:].strip().lower()
                    pv_map = {"g": "gemini", "o": "openai", "l": "ollama"}
                    pv = pv_map.get(pv, pv)
                    if pv in ("gemini", "openai", "ollama"):
                        eng.provider = pv
                        print(f"Switched to: {pv} ({eng.active_model_name()}) | Key={'SET' if eng.has_active_key() else 'missing'}")
                    else:
                        print("Use: /provider gemini | openai | ollama")
                elif u == "/logs":
                    pending = eng.drain_bg_logs()
                    if not pending:
                        print("No new background traces.")
                    else:
                        for ev, pl in pending:
                            _tr(ev, pl)
                elif u == "/export" or u.startswith("/export "):
                    out_p = u[7:].strip() or None
                    saved_p, cnt = eng.export_backup(out_p)
                    print(f"Backup saved: {saved_p} ({cnt} records). Note: isme plaintext hai — GitHub par upload mat karna.")
                elif u == "/import" or u.startswith("/import "):
                    in_p = u[7:].strip()
                    print(json.dumps(eng.import_backup(in_p), indent=2) if in_p else "Use: /import <backup_file.json>")
                elif u.startswith("/"):
                    cmd = u.split()[0].lower()
                    match = difflib.get_close_matches(cmd, VALID_COMMANDS, n=1, cutoff=0.55)
                    tip = f" Kya matlab '{match[0]}' tha?" if match else ""
                    print(f"[TIP] Unknown command '{cmd}'.{tip} (/help dekho)")
                else:
                    rep = eng.chat(u, ns=ns)
                    print(f"\nAI ({eng.provider}): {rep}\n")
            except Exception as exc:
                print(f"[ERROR] {exc}\n")
    finally:
        eng.close()


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--help" in args or "-h" in args:
        _print_usage()
    elif "--version" in args or "-v" in args:
        print(f"smem {VERSION}")
    elif "--setup" in args:
        setup_wizard(DEFAULT_ENV_FILE)
    elif "--doctor" in args:
        run_doctor()
    elif "--bench" in args:
        run_bench()
    elif "--selftest" in args:
        run_selftest()
    elif "--reindex" in args:
        with SmartMemoryEngine(auto_memory=False) as _e:
            print(f"Re-indexed {_e.rebuild_fts()} active facts in blinded FTS5 (v{FTS_VERSION}).")
    elif "--export" in args:
        idx = args.index("--export")
        out_f = args[idx + 1] if idx + 1 < len(args) and not args[idx + 1].startswith("-") else None
        with SmartMemoryEngine(auto_memory=False) as _e:
            p, c = _e.export_backup(out_f)
            print(f"Backup saved: {p} ({c} records). Private file — GitHub par mat dalna.")
    elif "--import" in args:
        idx = args.index("--import")
        if idx + 1 >= len(args):
            print("Use: python3 memory_engine_v5.py --import <backup.json>")
            sys.exit(1)
        with SmartMemoryEngine(auto_memory=False) as _e:
            print(json.dumps(_e.import_backup(args[idx + 1]), indent=2))
    elif "--ui" in args:
        port = 8765
        host = "127.0.0.1"
        tok = os.environ.get("SMEM_AUTH_TOKEN", "")
        open_ui = "--open" in args
        if "--port" in args and args.index("--port") + 1 < len(args):
            port = int(args[args.index("--port") + 1])
        if "--host" in args and args.index("--host") + 1 < len(args):
            host = args[args.index("--host") + 1]
        if "--token" in args and args.index("--token") + 1 < len(args):
            tok = args[args.index("--token") + 1]
        with SmartMemoryEngine(auto_memory=True) as _e:
            serve_http(_e, host=host, port=port, auth_token=tok, open_ui=open_ui)
    elif "--mcp" in args:
        run_mcp_stdio(SmartMemoryEngine(auto_memory=False))
    else:
        run_cli()
