#!/usr/bin/env python3
"""
Smart Memory Engine v4.0 (Library + Termux CLI)
Pure Python stdlib (optional: cryptography for Fernet AES, Termux:API for TTS).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import queue
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

try:
    from cryptography.fernet import Fernet, InvalidToken  # type: ignore

    HAS_FERNET = True
except ImportError:
    Fernet = None  # type: ignore
    InvalidToken = Exception  # type: ignore
    HAS_FERNET = False


DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "smart_memory_v4.db")
DEFAULT_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".memory_key")
DEFAULT_ENV_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

DEFAULT_RULES = [
    "Sirf Python use karo, no paid APIs",
    "Always keep answers concise",
]

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "how", "i", "in", "is", "it", "me", "my", "of", "on", "or", "tell",
    "that", "the", "to", "was", "what", "when", "where", "which", "who", "you",
    "your", "aur", "bhi", "hai", "hain", "ho", "hoon", "hu", "ka", "ke", "ki",
    "ko", "kya", "main", "mein", "mera", "mere", "meri", "mujh", "mujhe",
    "nahi", "par", "se", "tera", "tere", "teri", "tha", "the", "thi", "to",
    "tu", "tum", "tumhara", "aap", "aapka", "ye", "yeh", "wo", "woh", "ab",
}

HINGLISH_ALIASES = {
    "naam": "name",
    "nam": "name",
    "rehta": "live",
    "rehti": "live",
    "rahta": "live",
    "rahti": "live",
    "kaam": "work",
    "kam": "work",
    "pasand": "like",
    "shehar": "city",
    "shahar": "city",
    "umar": "age",
    "umr": "age",
    "bhasha": "language",
    "phone": "phone",
    "mobile": "phone",
    "number": "number",
}


def load_dotenv(path: str = DEFAULT_ENV_FILE) -> None:
    if not os.path.exists(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                    value = value[1:-1]
                if key and (key not in os.environ or not os.environ[key].strip()):
                    os.environ[key] = value
    except OSError:
        pass


class CryptoBox:
    """Fernet (AES-128-CBC + HMAC) when available, else authenticated XOR stream."""

    def __init__(self, key_file: str = DEFAULT_KEY_FILE) -> None:
        raw_secret = os.environ.get("MEMORY_SECRET", "").strip()
        if raw_secret:
            seed = raw_secret.encode("utf-8")
        else:
            seed = self._load_or_create_key(key_file)

        self._enc_key = hashlib.sha256(b"sme-enc:" + seed).digest()
        self._mac_key = hashlib.sha256(b"sme-mac:" + seed).digest()
        self._fernet = None
        if HAS_FERNET:
            fernet_key = base64.urlsafe_b64encode(hashlib.sha256(b"sme-f:" + seed).digest())
            self._fernet = Fernet(fernet_key)
            self.mode = "Fernet-AES"
        else:
            self.mode = "XOR-HMAC-fallback"

    @staticmethod
    def _load_or_create_key(key_file: str) -> bytes:
        if os.path.exists(key_file):
            with open(key_file, "rb") as fh:
                data = fh.read().strip()
                if data:
                    return data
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
        counter = 0
        while len(out) < length:
            block = hashlib.sha256(key + nonce + counter.to_bytes(4, "big")).digest()
            out.extend(block)
            counter += 1
        return bytes(out[:length])

    def encrypt(self, text: str) -> str:
        raw = text.encode("utf-8")
        if self._fernet is not None:
            token = self._fernet.encrypt(raw).decode("ascii")
            return "f1:" + token
        nonce = os.urandom(16)
        stream = self._xor_stream(self._enc_key, nonce, len(raw))
        ct = bytes(a ^ b for a, b in zip(raw, stream))
        mac = hmac.new(self._mac_key, nonce + ct, hashlib.sha256).digest()
        payload = base64.urlsafe_b64encode(nonce + mac + ct).decode("ascii")
        return "x1:" + payload

    def decrypt(self, token: str) -> str:
        if token.startswith("f1:"):
            if self._fernet is None:
                raise RuntimeError("Fernet-encrypted data requires 'cryptography' package.")
            return self._fernet.decrypt(token[3:].encode("ascii")).decode("utf-8")
        if token.startswith("x1:"):
            blob = base64.urlsafe_b64decode(token[3:].encode("ascii"))
            if len(blob) < 48:
                raise ValueError("Corrupted ciphertext.")
            nonce, mac, ct = blob[:16], blob[16:48], blob[48:]
            expected = hmac.new(self._mac_key, nonce + ct, hashlib.sha256).digest()
            if not hmac.compare_digest(mac, expected):
                raise ValueError("Ciphertext integrity check failed (wrong MEMORY_SECRET?).")
            stream = self._xor_stream(self._enc_key, nonce, len(ct))
            raw = bytes(a ^ b for a, b in zip(ct, stream))
            return raw.decode("utf-8")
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
        padded = f"^{t}$"
        if len(padded) < n:
            counts[padded] += 1
        else:
            for i in range(len(padded) - n + 1):
                counts[padded[i : i + n]] += 1
    return counts


def _cosine_counter(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    if not common:
        return 0.0
    dot = sum(a[k] * b[k] for k in common)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def _cosine_vec(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _extract_json(raw: str) -> Optional[Dict[str, Any]]:
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1)
    else:
        brace_start = text.find("{")
        brace_end = text.rfind("}")
        if brace_start != -1 and brace_end > brace_start:
            text = text[brace_start : brace_end + 1]
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


class SmartMemoryEngine:
    """Reusable, thread-safe local memory engine with Gemini & OpenAI connectors."""

    def __init__(
        self,
        db_path: str = DEFAULT_DB,
        key_file: str = DEFAULT_KEY_FILE,
        auto_memory: bool = True,
        provider: str = "gemini",
        trace_fn: Optional[Any] = None,
    ) -> None:
        load_dotenv()
        self.db_path = db_path
        self.crypto = CryptoBox(key_file)
        self.provider = provider
        self.gemini_model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        self.gemini_embed_model = os.environ.get("GEMINI_EMBED_MODEL", "").strip()
        self.openai_model = os.environ.get("OPENAI_MODEL", "").strip()
        self.auto_memory = auto_memory
        self.voice_enabled = False
        self.tts_bin = shutil.which("termux-tts-speak")
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._trace_fn = trace_fn or (
            lambda event, payload: print(f"[TRACE] {event} | {json.dumps(payload, ensure_ascii=False)}")
        )
        self._bg_logs: List[Tuple[str, Dict[str, Any]]] = []
        self._bg_queue: "queue.Queue[Optional[Tuple[str, str, str]]]" = queue.Queue()
        self._closed = False

        self._init_db()
        self._worker = threading.Thread(target=self._auto_memory_worker, daemon=True)
        self._worker.start()

    def _trace(self, event: str, payload: Dict[str, Any], background: bool = False) -> None:
        if background:
            with self._lock:
                self._bg_logs.append((event, payload))
                if len(self._bg_logs) > 50:
                    self._bg_logs = self._bg_logs[-50:]
        else:
            self._trace_fn(event, payload)

    def drain_bg_logs(self) -> List[Tuple[str, Dict[str, Any]]]:
        with self._lock:
            logs = list(self._bg_logs)
            self._bg_logs.clear()
            return logs

    def _init_db(self) -> None:
        with self._lock:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    ns TEXT NOT NULL,
                    type TEXT NOT NULL,
                    content TEXT NOT NULL,
                    embedding TEXT,
                    ts INTEGER NOT NULL,
                    updated_ts INTEGER NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_memories_ns_type
                ON memories (ns, type)
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            row = self._conn.execute(
                "SELECT value FROM meta WHERE key = 'seeded_default'"
            ).fetchone()
            if not row:
                now = int(time.time() * 1000)
                for rule_text in DEFAULT_RULES:
                    rid = uuid.uuid4().hex[:8]
                    self._conn.execute(
                        "INSERT INTO memories (id, ns, type, content, embedding, ts, updated_ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (rid, "default", "rule", self.crypto.encrypt(rule_text), None, now, now),
                    )
                self._conn.execute(
                    "INSERT INTO meta (key, value) VALUES ('seeded_default', '1')"
                )
            self._conn.commit()

    def _get_gemini_key(self) -> str:
        return (
            os.environ.get("GEMINI_API_KEY", "").strip()
            or os.environ.get("GOOGLE_API_KEY", "").strip()
        )

    def _get_openai_key(self) -> str:
        return os.environ.get("OPENAI_API_KEY", "").strip()

    def _http_post_json(
        self, url: str, body: Dict[str, Any], headers: Dict[str, str], timeout: int = 35
    ) -> Dict[str, Any]:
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
            data = self._http_post_json(
                url,
                {"content": {"parts": [{"text": text}]}},
                {"x-goog-api-key": api_key},
                timeout=15,
            )
            values = (data.get("embedding") or {}).get("values")
            if isinstance(values, list) and values:
                return [float(x) for x in values]
        except Exception:
            return None
        return None

    def save(
        self, text: str, ns: str = "default", mem_type: str = "fact", background: bool = False
    ) -> str:
        text = text.strip()
        if not text:
            raise ValueError("Empty memory text.")
        mid = uuid.uuid4().hex[:8]
        now = int(time.time() * 1000)
        enc = self.crypto.encrypt(text)
        emb = self._embed_text(text) if mem_type == "fact" else None
        emb_json = json.dumps(emb) if emb else None
        with self._lock:
            self._conn.execute(
                "INSERT INTO memories (id, ns, type, content, embedding, ts, updated_ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (mid, ns, mem_type, enc, emb_json, now, now),
            )
            self._conn.commit()
        self._trace("hook:onSave", {"id": mid, "ns": ns, "type": mem_type}, background=background)
        return mid

    def update(self, mid: str, text: str, ns: str = "default", background: bool = False) -> bool:
        text = text.strip()
        if not text:
            return False
        now = int(time.time() * 1000)
        enc = self.crypto.encrypt(text)
        emb = self._embed_text(text)
        emb_json = json.dumps(emb) if emb else None
        with self._lock:
            cur = self._conn.execute(
                "UPDATE memories SET content = ?, embedding = ?, updated_ts = ? WHERE id = ? AND ns = ? AND type = 'fact'",
                (enc, emb_json, now, mid, ns),
            )
            self._conn.commit()
            changed = cur.rowcount > 0
        if changed:
            self._trace("hook:onUpdate", {"id": mid, "ns": ns}, background=background)
        return changed

    def delete(self, mid: str, ns: str = "default") -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memories WHERE id = ? AND ns = ?",
                (mid, ns),
            )
            self._conn.commit()
            deleted = cur.rowcount > 0
        if deleted:
            self._trace("hook:onDelete", {"id": mid, "ns": ns})
        return deleted

    def list_namespace(self, ns: str = "default") -> Dict[str, List[Dict[str, Any]]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, type, content, ts, updated_ts FROM memories WHERE ns = ? ORDER BY ts ASC",
                (ns,),
            ).fetchall()
        pinned: List[Dict[str, Any]] = []
        facts: List[Dict[str, Any]] = []
        for r in rows:
            try:
                plain = self.crypto.decrypt(r["content"])
            except Exception as exc:
                plain = f"[decrypt-error: {exc}]"
            if r["type"] == "rule":
                pinned.append({"id": r["id"], "text": plain})
            else:
                facts.append(
                    {
                        "id": r["id"],
                        "type": r["type"],
                        "text": plain,
                        "ts": r["ts"],
                        "updated_ts": r["updated_ts"],
                    }
                )
        return {"pinnedRules": pinned, "memories": facts}

    def retrieve(
        self,
        query: str,
        ns: str = "default",
        top_k: int = 5,
        min_score: float = 0.18,
        emit_trace: bool = True,
    ) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, content, embedding, ts, updated_ts FROM memories WHERE ns = ? AND type = 'fact'",
                (ns,),
            ).fetchall()

        if not rows:
            if emit_trace:
                self._trace("hook:onRetrieve", {"count": 0, "ns": ns})
            return []

        q_tokens = _tokenize(query)
        q_set = set(q_tokens)
        q_grams = _char_ngrams(q_tokens, 3)
        q_emb = self._embed_text(query) if self.gemini_embed_model else None
        now_ms = int(time.time() * 1000)

        scored: List[Dict[str, Any]] = []
        for r in rows:
            try:
                plain = self.crypto.decrypt(r["content"])
            except Exception:
                continue

            d_tokens = _tokenize(plain)
            d_set = set(d_tokens)
            d_grams = _char_ngrams(d_tokens, 3)

            if q_set and d_set:
                overlap = len(q_set & d_set)
                q_recall = overlap / len(q_set)
                jaccard = overlap / len(q_set | d_set)
                lex_score = 0.7 * q_recall + 0.3 * jaccard
            else:
                lex_score = 0.0

            ngram_score = _cosine_counter(q_grams, d_grams)
            emb_score = 0.0
            has_emb = False
            if q_emb and r["embedding"]:
                try:
                    d_emb = json.loads(r["embedding"])
                    emb_score = max(0.0, _cosine_vec(q_emb, d_emb))
                    has_emb = True
                except Exception:
                    has_emb = False

            if has_emb:
                base = 0.55 * emb_score + 0.30 * lex_score + 0.15 * ngram_score
            else:
                base = 0.65 * lex_score + 0.35 * ngram_score

            if base >= min_score:
                age_days = max(0.0, (now_ms - r["updated_ts"]) / 86_400_000.0)
                recency = 0.05 / (1.0 + age_days / 30.0)
                scored.append(
                    {
                        "id": r["id"],
                        "text": plain,
                        "ts": r["ts"],
                        "score": round(base + recency, 4),
                    }
                )

        scored.sort(key=lambda item: item["score"], reverse=True)
        top = scored[:top_k]
        if emit_trace:
            self._trace("hook:onRetrieve", {"count": len(top), "ns": ns})
        return top

    def build_context(self, query: str, ns: str = "default", top_k: int = 5) -> Dict[str, Any]:
        ns_data = self.list_namespace(ns)
        relevant = self.retrieve(query, ns=ns, top_k=top_k, emit_trace=True)
        system_lines = [
            "You are a helpful AI assistant connected to a local namespace-isolated Smart Memory Engine.",
            "Answer in the user's language (Hindi/Hinglish/English).",
            "Follow all pinned rules strictly.",
            "For personal facts about the user (like name, location, project), ONLY use the Retrieved Memories below. "
            "If a personal fact is not present there, honestly say you do not know it.",
        ]
        if ns_data["pinnedRules"]:
            system_lines.append("\nPinned Rules:")
            for r in ns_data["pinnedRules"]:
                system_lines.append(f"- {r['text']}")
        if relevant:
            system_lines.append("\nRetrieved Memories:")
            for m in relevant:
                system_lines.append(f"- [{m['id']}] {m['text']}")
        return {
            "system_prompt": "\n".join(system_lines),
            "pinnedRules": ns_data["pinnedRules"],
            "memories": relevant,
        }

    def _call_gemini(self, system_prompt: str, user_text: str, timeout: int = 40) -> Tuple[str, int]:
        api_key = self._get_gemini_key()
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY missing. Set it in .env or via export GEMINI_API_KEY=...")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.gemini_model}:generateContent"
        body = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        }
        start = time.time()
        data = self._http_post_json(url, body, {"x-goog-api-key": api_key}, timeout=timeout)
        ms = int((time.time() - start) * 1000)
        candidates = data.get("candidates") or []
        if not candidates:
            raise RuntimeError(f"Empty Gemini response: {str(data)[:200]}")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        reply = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p).strip()
        return reply, ms

    def _call_openai(self, system_prompt: str, user_text: str, timeout: int = 40) -> Tuple[str, int]:
        api_key = self._get_openai_key()
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY missing. Set it in .env or via export OPENAI_API_KEY=...")
        if not self.openai_model:
            raise RuntimeError("OPENAI_MODEL missing. Set it in .env or via export OPENAI_MODEL=...")
        url = "https://api.openai.com/v1/chat/completions"
        body = {
            "model": self.openai_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
        }
        start = time.time()
        data = self._http_post_json(
            url,
            body,
            {"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
        ms = int((time.time() - start) * 1000)
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"Empty OpenAI response: {str(data)[:200]}")
        reply = ((choices[0].get("message") or {}).get("content") or "").strip()
        return reply, ms

    def call_llm(self, system_prompt: str, user_text: str, emit_trace: bool = True) -> str:
        if self.provider == "openai":
            reply, ms = self._call_openai(system_prompt, user_text)
            model = self.openai_model
        else:
            reply, ms = self._call_gemini(system_prompt, user_text)
            model = self.gemini_model
        if emit_trace:
            self._trace("llm_latency", {"ms": ms, "provider": self.provider, "model": model})
        return reply

    def chat(self, user_text: str, ns: str = "default") -> str:
        ctx = self.build_context(user_text, ns=ns)
        reply = self.call_llm(ctx["system_prompt"], user_text, emit_trace=True)
        if self.auto_memory and len(user_text.strip()) >= 8 and not self._closed:
            self._bg_queue.put((ns, user_text, reply))
        if self.voice_enabled:
            self.speak(reply)
        return reply

    def _auto_memory_worker(self) -> None:
        extractor_sys = (
            "You extract ONLY durable, explicit personal facts or preferences stated by the user "
            "(name, city, project, stack, goal, habit). Ignore questions, greetings, and temporary chatter. "
            "If the new fact updates or contradicts an existing memory, use action='UPDATE' with that memory's exact id. "
            "If it is a genuinely new durable fact, use action='SAVE'. Otherwise use action='NONE'. "
            'Return strict JSON only: {"action":"NONE|SAVE|UPDATE","id":"","fact":""}'
        )
        while True:
            item = self._bg_queue.get()
            if item is None:
                self._bg_queue.task_done()
                break
            ns, user_text, _assistant_reply = item
            try:
                existing = self.list_namespace(ns)["memories"]
                mem_lines = "\n".join(f"- [{m['id']}] {m['text']}" for m in existing[-20:]) or "(none)"
                prompt = f"Existing memories in namespace '{ns}':\n{mem_lines}\n\nUser message:\n{user_text}"
                raw = self.call_llm(extractor_sys, prompt, emit_trace=False)
                parsed = _extract_json(raw)
                if not parsed:
                    continue
                action = str(parsed.get("action", "NONE")).upper().strip()
                fact = str(parsed.get("fact", "")).strip()
                target_id = str(parsed.get("id", "")).strip()
                if action == "SAVE" and fact:
                    if not any(m["text"].lower() == fact.lower() for m in existing):
                        mid = self.save(fact, ns=ns, mem_type="fact", background=True)
                        self._trace("hook:autoSave", {"id": mid, "ns": ns, "fact": fact}, background=True)
                elif action == "UPDATE" and target_id and fact:
                    if self.update(target_id, fact, ns=ns, background=True):
                        self._trace("hook:autoUpdate", {"id": target_id, "ns": ns, "fact": fact}, background=True)
            except Exception as exc:
                self._trace("hook:autoError", {"ns": ns, "err": str(exc)[:120]}, background=True)
            finally:
                self._bg_queue.task_done()

    def speak(self, text: str) -> None:
        if not self.tts_bin:
            return
        try:
            subprocess.Popen(
                [self.tts_bin, text[:400]],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._bg_queue.put(None)
        self._worker.join(timeout=2.5)
        with self._lock:
            self._conn.close()


def run_cli() -> None:
    engine = SmartMemoryEngine()
    ns = "default"
    tts_status = "Termux-TTS Ready" if engine.tts_bin else "Not installed"
    print("=== Smart Memory Engine v4.0 (Python + SQLite + Hybrid + Auto-Mem) ===")
    print(f"Encryption: {engine.crypto.mode} | TTS Voice: {tts_status} | Auto-Mem: ON")
    print(f"Provider: {engine.provider} ({engine.gemini_model}) | DB: {os.path.basename(engine.db_path)}")
    print(
        "Commands: /save <fact> | /rule <rule> | /del <id> | /ns <name> | "
        "/mem | /search <q> | /auto | /voice | /provider <gemini|openai> | /logs | /exit"
    )
    if not engine._get_gemini_key():
        print("[!] GEMINI_API_KEY abhi set nahi hai. .env mein add karo ya 'export GEMINI_API_KEY=...' chalao.")
    print()

    try:
        while True:
            bg_logs = engine.drain_bg_logs()
            for ev, payload in bg_logs:
                print(f"[TRACE] {ev} | {json.dumps(payload, ensure_ascii=False)}")

            try:
                user_in = input(f"[{ns}] You: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break

            if not user_in:
                continue

            if user_in == "/exit":
                break
            if user_in == "/mem":
                print(json.dumps(engine.list_namespace(ns), indent=2, ensure_ascii=False))
                continue
            if user_in.startswith("/save "):
                fact = user_in[6:].strip()
                if fact:
                    mid = engine.save(fact, ns=ns, mem_type="fact")
                    print(f"Saved [{mid}]")
                continue
            if user_in.startswith("/rule "):
                rule = user_in[6:].strip()
                if rule:
                    rid = engine.save(rule, ns=ns, mem_type="rule")
                    print(f"Rule pinned [{rid}]")
                continue
            if user_in.startswith("/del "):
                target = user_in[5:].strip()
                print("Deleted." if engine.delete(target, ns=ns) else "ID not found in current namespace.")
                continue
            if user_in.startswith("/ns "):
                new_ns = re.sub(r"[^a-zA-Z0-9_-]", "", user_in[4:].strip())
                if new_ns:
                    ns = new_ns
                    print(f"Switched namespace to: {ns}")
                continue
            if user_in.startswith("/search "):
                q = user_in[8:].strip()
                hits = engine.retrieve(q, ns=ns, top_k=5, emit_trace=True)
                print(json.dumps(hits, indent=2, ensure_ascii=False))
                continue
            if user_in == "/auto":
                engine.auto_memory = not engine.auto_memory
                print(f"Auto-memory: {'ON' if engine.auto_memory else 'OFF'}")
                continue
            if user_in == "/voice":
                if not engine.tts_bin:
                    print("Termux TTS nahi mila. Termux:API install karke 'pkg install termux-api' chalao.")
                else:
                    engine.voice_enabled = not engine.voice_enabled
                    print(f"Voice TTS: {'ON' if engine.voice_enabled else 'OFF'}")
                continue
            if user_in.startswith("/provider "):
                prov = user_in[10:].strip().lower()
                if prov in ("gemini", "openai"):
                    engine.provider = prov
                    print(f"Switched provider to: {prov}")
                else:
                    print("Use: /provider gemini OR /provider openai")
                continue
            if user_in == "/logs":
                pending = engine.drain_bg_logs()
                if not pending:
                    print("No new background traces.")
                else:
                    for ev, payload in pending:
                        print(f"[TRACE] {ev} | {json.dumps(payload, ensure_ascii=False)}")
                continue

            try:
                reply = engine.chat(user_in, ns=ns)
                label = "ChatGPT" if engine.provider == "openai" else "Gemini"
                print(f"\n{label}: {reply}\n")
            except Exception as exc:
                print(f"[ERROR] {exc}\n")
    finally:
        engine.close()


if __name__ == "__main__":
    run_cli()
