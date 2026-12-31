"""One independently encrypted SQLite database per OAuth subject."""
import contextlib
import hashlib
import hmac
import os
import re
import shutil
import sqlite3
import threading
from pathlib import Path
from . import Memory, SmartMemoryEngine

def checked_ns(ns):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", ns):
        raise ValueError("Invalid namespace")
    # Preserve existing namespace case; reject rather than silently sanitize.
    return ns

# SQLite uses up to 1024 4-KiB pages per new DB. Budget another DB
# for journals plus shared free space. No files are preallocated.
DISK_RESERVE = 32 * 1024**2
ACCOUNT_BUDGET = 8 * 1024**2
MAX_LOCAL_STORES = 10_000

def account_limit(setting):
    if setting == "auto":
        return None
    try:
        value = int(setting)
    except (ValueError, TypeError):
        raise ValueError("Invalid user capacity") from None
    if not 1 <= value <= MAX_LOCAL_STORES:
        raise ValueError("Invalid user capacity")
    return value


class PublicMemory:
    def __init__(self, root, issuer, master, max_users="auto"):
        self.root = Path(root)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.root.is_symlink():
            raise ValueError("Memory data directory must not be a symbolic link")
        os.chmod(self.root, 0o700)
        self.issuer = issuer
        self.master = bytes.fromhex(master)
        if len(self.master) != 32:
            raise ValueError("Master key must be 32 random bytes in hex")
        self.max_users = account_limit(max_users)
        # Single service process. Limit lock lifetime to active requests.
        self._guard = threading.Lock()
        self._locks = {}

    @contextlib.contextmanager
    def _exclusive(self, path):
        with self._guard:
            lock, count = self._locks.get(path, (None, 0))
            lock = lock or threading.RLock()
            self._locks[path] = lock, count + 1
        try:
            with lock:
                yield
        finally:
            with self._guard:
                remaining = self._locks[path][1] - 1
                if remaining:
                    self._locks[path] = lock, remaining
                else:
                    del self._locks[path]

    def _reserve(self, path):
        # Reserve a durable slot before releasing the admission lock.
        with self._guard:
            if path.exists():
                return
            # One service process owns this directory. Re-evaluate at first
            # write, never on read, and never evict an existing account.
            used = sum(1 for _ in self.root.glob("*.sqlite3"))
            if used >= (self.max_users or MAX_LOCAL_STORES):
                raise ValueError("Service capacity reached")
            free = shutil.disk_usage(self.root).free
            # Count a full growth budget even for partially filled stores.
            # This deliberately errs toward declining new registrations.
            if free < DISK_RESERVE + (used + 1) * ACCOUNT_BUDGET:
                raise ValueError("Insufficient storage for a new account")
            path.touch(mode=0o600, exist_ok=False)

    def _digest(self, domain, subject):
        return hmac.new(self.master, (domain + "\0" + self.issuer + "\0" + subject).encode(), hashlib.sha256).hexdigest()

    @contextlib.contextmanager
    def open(self, subject, *, read_only=False):
        if not subject:
            raise ValueError("Missing authenticated subject")
        path = self.root / (self._digest("database", subject) + ".sqlite3")
        with self._exclusive(path):
            try:
                transient = read_only and not path.exists()
                if not transient and not path.exists():
                    self._reserve(path)
                # The path-resolving wrapper turns SQLite's special name into a file.
                engine = SmartMemoryEngine if transient else Memory
                with engine(db_path=":memory:" if transient else str(path),
                            env_file="", secret=self._digest("encryption", subject),
                            auto_memory=False, provider="memory-only", auto_migrate=False) as m:
                    m.gemini_embed_model = ""
                    if getattr(m.crypto, "fernet", None) is None and getattr(m.crypto, "_fernet", None) is None:
                        raise RuntimeError("Encryption unavailable")
                    if not transient:
                        os.chmod(path, 0o600)
                    m._conn.execute("PRAGMA secure_delete=ON")
                    m._conn.execute("PRAGMA max_page_count=1024")
                    if read_only:
                        m._conn.execute("PRAGMA query_only=ON")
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
