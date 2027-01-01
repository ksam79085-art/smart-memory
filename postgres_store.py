"""Experimental direct PostgreSQL snapshot transport; no Supabase cloud API key.

Works with SharedMemory (AES-GCM snapshots, per-subject HMAC isolation).
Run on two origins with the SAME issuer, master key, store ID and database.
The SQL control row serializes CAS capacity and admission globally.
"""
from contextlib import contextmanager
import asyncio
import os
from pathlib import Path
from urllib.parse import urlsplit
import hmac
from math import ceil
import re
from uuid import UUID

import psycopg
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from .shared_store import MAX_DB, SharedMemory, OriginGuard

MAX_ACCOUNTS=100
MAX_BYTES=128*1024**2
MAX_RATE_SUBJECTS=10000
SUBJECT_RATE=12
SUBJECT_BURST=40
GLOBAL_RATE=120
GLOBAL_BURST=120

def binding_for(issuer, master, store_id):
    key=bytes.fromhex(master)
    if len(key)!=32:
        raise ValueError("Invalid master key")
    identity=str(UUID(store_id))
    return hmac.digest(key,("postgres-store-v1\0"+issuer.rstrip("/")+"/\0"+identity).encode(),"sha256").hex()

def identifier_check(identifier):
    if not isinstance(identifier,str) or not re.fullmatch(r"[0-9a-f]{64}",identifier):
        raise ValueError("Invalid snapshot identifier")

class PostgresSnapshots:
    def __init__(self, dsn, binding, *, allow_local_test=False, initialize=False):
        ca_path=os.getenv("SMEM_PG_CA_PATH","")
        if ca_path:
            if allow_local_test or not Path(ca_path).is_absolute() or not Path(ca_path).is_file():
                raise ValueError("Invalid PostgreSQL CA path")
            dsn=make_conninfo(dsn,sslrootcert=ca_path)
        self.dsn=dsn
        identifier_check(binding)
        self.binding=binding
        try:
            opts=conninfo_to_dict(dsn)
        except psycopg.Error:
            raise ValueError("Invalid PostgreSQL connection settings") from None
        if allow_local_test:
            if opts.get("host") not in ("127.0.0.1","localhost") or opts.get("sslmode")!="disable":
                raise ValueError("Test-only DSN must target disposable loopback")
        elif opts.get("sslmode")!="verify-full" or not opts.get("host") or not opts.get("sslrootcert"):
            raise ValueError("TLS verify-full and an explicit CA certificate required")
        if initialize:
            # Explicit owner-only initialization; app credentials cannot perform it.
            with self._tx(check=False) as db:
                db.execute("INSERT INTO smem_shared.control(singleton,binding,global_tokens,rate_at) "
                           "VALUES(true,%s,120,extract(epoch from clock_timestamp()))",(binding,))
        with self._tx():
            pass

    @contextmanager
    def _tx(self, *, check=True):
        try:
            with psycopg.connect(self.dsn,connect_timeout=5,prepare_threshold=None,
                                 application_name="smart-brain-postgres") as db:
                db.execute("SET LOCAL statement_timeout='5s'")
                db.execute("SET LOCAL lock_timeout='3s'")
                if check:
                    row=db.execute("SELECT binding FROM smem_shared.control WHERE singleton").fetchone()
                    if not row or not hmac.compare_digest(row[0],self.binding):
                        raise RuntimeError("Wrong or uninitialized shared PostgreSQL store")
                yield db
        except psycopg.Error as exc:
            # Only classify locally; never log an exception string, DSN or query.
            detail=str(exc).lower()
            state=getattr(exc,"sqlstate",None)
            if "certificate" in detail or "ssl" in detail or "tls" in detail:
                category="tls"
            elif "could not translate host" in detail or "name resolution" in detail or "name or service not known" in detail:
                category="dns"
            elif state in ("28000","28P01") or "password authentication" in detail or "tenant or user not found" in detail or "authentication failed" in detail:
                category="authentication"
            elif "timeout" in detail or "timed out" in detail:
                category="timeout"
            elif "connection refused" in detail or "network is unreachable" in detail:
                category="network"
            elif state=="42501":
                category="permissions"
            else:
                category="database"
            raise RuntimeError(f"Shared PostgreSQL storage unavailable ({category}); check current history before retrying") from None

    def check_ready(self):
        # Verify the authoritative binding with a read-only transaction.
        with self._tx() as db:
            db.execute("SELECT 1").fetchone()
        return True

    def get(self, identifier):
        identifier_check(identifier)
        with self._tx() as db:
            row=db.execute("SELECT version,ciphertext FROM smem_shared.snapshots WHERE identifier=%s",
                           (identifier,)).fetchone()
            if row is None:
                return 0,b""
            version,data=row[0],bytes(row[1])
            if version<=0 or not 29<=len(data)<=MAX_DB+28:
                raise RuntimeError("Invalid shared snapshot")
            return version,data

    def put(self, identifier, version, data):
        identifier_check(identifier)
        if type(version) is not int or version<0 or not isinstance(data,bytes) or not 29<=len(data)<=MAX_DB+28:
            raise ValueError("Invalid snapshot write")
        with self._tx() as db:
            count,size=db.execute("SELECT snapshot_count,total_bytes FROM smem_shared.control "
                                  "WHERE singleton FOR UPDATE").fetchone()
            prior=db.execute("SELECT version,octet_length(ciphertext) FROM smem_shared.snapshots "
                             "WHERE identifier=%s",(identifier,)).fetchone()
            if (prior[0] if prior else 0)!=version:
                raise ValueError("Concurrent update. Refresh history and retry.")
            new_count=count+(prior is None)
            new_size=size-(prior[1] if prior else 0)+len(data)
            if new_count>MAX_ACCOUNTS or new_size>MAX_BYTES:
                raise ValueError("Shared PostgreSQL capacity reached")
            if prior:
                result=db.execute("UPDATE smem_shared.snapshots SET version=%s,ciphertext=%s "
                                  "WHERE identifier=%s AND version=%s",(version+1,data,identifier,version))
                if result.rowcount!=1:
                    raise ValueError("Concurrent update. Refresh history and retry.")
            else:
                db.execute("INSERT INTO smem_shared.snapshots(identifier,version,ciphertext) VALUES(%s,1,%s)",
                           (identifier,data))
            db.execute("UPDATE smem_shared.control SET snapshot_count=%s,total_bytes=%s WHERE singleton",
                       (new_count,new_size))
        # Context manager commits here. Ambiguous transport/commit errors fail closed.

    @staticmethod
    def _refill(tokens,last,cap,rate,now):
        return min(cap,tokens+max(0,now-last)*rate/60)

    def admit(self, identifier):
        identifier_check(identifier)
        with self._tx() as db:
            global_tokens,last=db.execute("SELECT global_tokens,rate_at FROM smem_shared.control "
                                         "WHERE singleton FOR UPDATE").fetchone()
            now=float(db.execute("SELECT extract(epoch from clock_timestamp())").fetchone()[0])
            db.execute("DELETE FROM smem_shared.subject_rate WHERE rate_at<=%s AND "
                       "tokens+(%s-rate_at)*%s/60 >= %s",(now,now,SUBJECT_RATE,SUBJECT_BURST))
            row=db.execute("SELECT tokens,rate_at FROM smem_shared.subject_rate WHERE identifier=%s",
                           (identifier,)).fetchone()
            sub_tokens,sub_at=row if row else (SUBJECT_BURST,now)
            g=self._refill(global_tokens,last,GLOBAL_BURST,GLOBAL_RATE,now)
            s=self._refill(sub_tokens,sub_at,SUBJECT_BURST,SUBJECT_RATE,now)
            delays=[]
            if g<1: delays.append(max(1,ceil((1-g)*60/GLOBAL_RATE)))
            if s<1: delays.append(max(1,ceil((1-s)*60/SUBJECT_RATE)))
            if row is None and db.execute("SELECT count(*) FROM smem_shared.subject_rate").fetchone()[0]>=MAX_RATE_SUBJECTS:
                delays.append(5)
            if delays:
                raise ValueError(f"Shared rate limit reached; retry after {max(delays)} seconds")
            db.execute("UPDATE smem_shared.control SET global_tokens=%s,rate_at=%s WHERE singleton",
                       (g-1,max(now,last)))
            db.execute("INSERT INTO smem_shared.subject_rate(identifier,tokens,rate_at) VALUES(%s,%s,%s) "
                       "ON CONFLICT(identifier) DO UPDATE SET tokens=excluded.tokens,rate_at=excluded.rate_at",
                       (identifier,s-1,max(now,sub_at)))

def postgres_memory(issuer,master,store_id,dsn,*,allow_local_test=False):
    return SharedMemory(issuer.rstrip("/")+"/",master,PostgresSnapshots(
        dsn,binding_for(issuer,master,store_id),allow_local_test=allow_local_test))


class PostgresOriginGuard(OriginGuard):
    """Authenticate the fixed gateway and prove current shared DB readiness."""
    def __init__(self, app, store, resource, token):
        if not isinstance(token,str) or len(token)<40 or not token.isascii():
            raise ValueError("A distinct gateway secret is required")
        self.app=app
        self.token=token.encode()
        self.host=urlsplit(resource).netloc.encode()
        self.store_id=store.remote.binding
        identifier_check(self.store_id)
        self.remote=store.remote

    async def ready(self):
        try:
            return await asyncio.to_thread(self.remote.check_ready)
        except Exception:
            # Never return the database credential or underlying error.
            return False
