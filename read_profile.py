"""Content-free timing and a bounded encrypted response cache.

The cache is not a source of truth: every shared read must fetch the current
authoritative revision and ciphertext before using an entry. A cache hit skips
the decrypted temporary SQLite DB, integrity check, and query/projection.
"""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import hmac
import json
import os
from threading import Lock
from time import perf_counter, monotonic, time
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

PROFILE = ContextVar("smart_brain_profile", default=None)
REQUEST_START = ContextVar("smart_brain_request_start", default=None)


class Trace:
    def __init__(self):
        self.started = perf_counter()
        self.request_started = REQUEST_START.get()
        self.phases = {}
        self.wrapper_enter = self.wrapper_exit = self.handler_enter = None
        self.row = None

    def response_meta(self):
        # Origin HTTP request entry (before OAuth/SDK dispatch) to completed
        # SDK result conversion, excluding the last HTTP encoding and relay.
        # A direct non-HTTP SDK invocation falls back to its call boundary.
        start = self.request_started if self.request_started is not None else self.started
        return {"server_ms":round((perf_counter()-start)*1000,2),
                "cache_hit":getattr(self,"cache",None)=="hit",
                "timing_scope":"origin_application" if self.request_started is not None else "sdk_call"}

    def timing(self):
        end = perf_counter()
        parts = dict(self.phases)
        parts["sdk_total_ms"] = (end-self.started)*1000
        if self.wrapper_enter is not None:
            parts["sdk_input_processing_ms"] = (self.wrapper_enter-self.started)*1000
        if self.wrapper_enter is not None and self.handler_enter is not None:
            parts["queue_and_dispatch_ms"] = (self.handler_enter-self.wrapper_enter)*1000
        if self.wrapper_exit is not None:
            # Includes SDK validation and conversion of the return value to MCP
            # content blocks (not final HTTP JSON encoding/network transport).
            parts["sdk_output_conversion_ms"] = (end-self.wrapper_exit)*1000
        return {k:round(v,3) for k,v in parts.items()}


@contextmanager
def measure(name):
    trace=PROFILE.get()
    if trace is None:
        yield
        return
    start=perf_counter()
    try:
        yield
    finally:
        trace.phases[name]=trace.phases.get(name,0.0)+(perf_counter()-start)*1000


def mark_cache(hit):
    trace=PROFILE.get()
    if trace is not None:
        trace.cache="hit" if hit else "miss"


class ResponseCache:
    """Small LRU with a 5s ceiling, per-identity eviction and encrypted bytes."""
    def __init__(self, *, ttl=5.0, max_entries=64, max_bytes=2*1024**2, clock=monotonic, wall=time):
        if not 0 < ttl <= 5 or not 0 < max_entries <= 128 or not 0 < max_bytes <= 4*1024**2:
            raise ValueError("Invalid read cache limits")
        self.ttl,self.max_entries,self.max_bytes=ttl,max_entries,max_bytes
        self.clock,self.wall=clock,wall
        self.cipher=AESGCM(os.urandom(32))
        self.secret=os.urandom(32)
        self.rows=OrderedDict()
        self.size=0
        self._lock=Lock()

    def key(self, owner, request):
        # Scope and query data only appear in a keyed digest, never as cache keys.
        return hmac.digest(self.secret,json.dumps([owner,request],ensure_ascii=False,
                           separators=(",",":"),sort_keys=True).encode(),"sha256")

    def _remove(self,key):
        entry=self.rows.pop(key,None)
        if entry is not None:
            self.size-=len(entry[-1])

    def _prune(self, mono, wall):
        for key,e in list(self.rows.items()):
            if mono>=e[1] or wall<e[2] or wall>=e[3]:
                self._remove(key)

    def invalidate(self,owner):
        with self._lock:
            for key,e in list(self.rows.items()):
                if e[0]==owner:
                    self._remove(key)

    def get(self,key,version,fingerprint):
        mono,wall=self.clock(),self.wall()
        with self._lock:
            self._prune(mono,wall)
            entry=self.rows.get(key)
            if entry is None:
                return None
            if entry[4]!=version or not hmac.compare_digest(entry[5],fingerprint):
                self._remove(key)
                return None
            self.rows.move_to_end(key)
            data=entry[-1]
        try:
            with measure("cache_decode_ms"):
                value=json.loads(self.cipher.decrypt(data[:12],data[12:],key))
            # Recheck after decoding in case the short wall-clock boundary
            # elapses while a request is calculating/decrypting its projection.
            wall=self.wall()
            if self.clock()>=entry[1] or wall<entry[2] or wall>=entry[3]:
                with self._lock:
                    if self.rows.get(key) is entry:
                        self._remove(key)
                return None
            return value
        except (InvalidTag,ValueError,UnicodeError):
            # This optional cache must never turn a valid authoritative read into
            # an error or fall back to unvalidated data.
            with self._lock:
                self._remove(key)
            return None

    def put(self,key,owner,version,fingerprint,value,valid_until,read_wall):
        mono,wall=self.clock(),self.wall()
        if wall<read_wall or wall>=valid_until:
            return
        with measure("cache_encode_ms"):
            data=json.dumps(value,ensure_ascii=False,separators=(",",":")).encode()
            if len(data)+28>self.max_bytes:
                return
            nonce=os.urandom(12)
            sealed=nonce+self.cipher.encrypt(nonce,data,key)
        with self._lock:
            self._prune(mono,wall)
            self._remove(key)
            self.rows[key]=(owner,mono+self.ttl,read_wall,valid_until,version,fingerprint,sealed)
            self.size+=len(sealed)
            while self.size>self.max_bytes or len(self.rows)>self.max_entries:
                self._remove(next(iter(self.rows)))
