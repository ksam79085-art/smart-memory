"""One independently encrypted SQLite database per OAuth subject."""
import contextlib
import hashlib
import hmac
import os
import re
import sqlite3
import threading
from pathlib import Path
from . import Memory

def checked_ns(ns):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ns):
        raise ValueError("Invalid namespace")
    # Preserve existing namespace case; reject rather than silently sanitize.
    return ns

class PublicMemory:
    def __init__(self, root, issuer, master, max_users=50):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.issuer = issuer
        self.master = bytes.fromhex(master)
        if len(self.master) != 32:
            raise ValueError("Master key must be 32 random bytes in hex")
        self.max_users = max_users
        self.lock = threading.RLock()

    def _digest(self, domain, subject):
        return hmac.new(self.master, (domain + "\0" + self.issuer + "\0" + subject).encode(), hashlib.sha256).hexdigest()

    @contextlib.contextmanager
    def open(self, subject):
        if not subject:
            raise ValueError("Missing authenticated subject")
        with self.lock:
            path = self.root / (self._digest("database", subject) + ".sqlite3")
            if not path.exists() and len(list(self.root.glob("*.sqlite3"))) >= self.max_users:
                raise ValueError("Service capacity reached")
            try:
                with Memory(db_path=str(path), env_file="", secret=self._digest("encryption", subject),
                            auto_memory=False, auto_migrate=False) as m:
                    m.gemini_embed_model = ""
                    if getattr(m.crypto, "fernet", None) is None and getattr(m.crypto, "_fernet", None) is None:
                        raise RuntimeError("Encryption unavailable")
                    os.chmod(path, 0o600)
                    m._conn.execute("PRAGMA secure_delete=ON")
                    m._conn.execute("PRAGMA max_page_count=1024")
                    yield m
            except sqlite3.Error:
                raise RuntimeError("Memory storage unavailable or full") from None

    @staticmethod
    def delete_chain(m, ns, mid):
        with m._lock, m._conn:
            rows = m._conn.execute("SELECT id, prev_id FROM memories WHERE ns=?", (ns,)).fetchall()
            parents = {r["id"]: r["prev_id"] for r in rows}
            if mid not in parents:
                return False
            chain = {mid}
            while True:
                more = {k for k,v in parents.items() if v in chain} | {parents[k] for k in chain if parents[k] in parents}
                if more <= chain:
                    break
                chain |= more
            for k in chain:
                m._remove_index(k)
                m._conn.execute("DELETE FROM memories WHERE ns=? AND id=?", (ns,k))
        m._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        return True
