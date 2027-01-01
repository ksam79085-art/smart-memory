"""Opt-in shared encrypted storage. Never fall back to an empty local database."""
from contextlib import contextmanager, closing
import hmac
import os
from pathlib import Path
import sqlite3
import tempfile
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from .public_memory import PublicMemory

MAX_DB = 4 * 1024 * 1024


def check_db(path):
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Invalid SQLite snapshot")
        return db.execute("SELECT count(*) FROM memories").fetchone()[0]


def snapshot(path):
    # SQLite's backup API includes committed WAL entries.
    with tempfile.TemporaryDirectory() as directory:
        out = Path(directory)/"snapshot.sqlite3"
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(out)) as dest:
                src.backup(dest)
                dest.execute("PRAGMA journal_mode=DELETE")
        if out.stat().st_size > MAX_DB:
            raise ValueError("Snapshot too large")
        check_db(out)
        return out.read_bytes()


class SnapshotClient:
    def __init__(self, url, token):
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.password is not None or parsed.path not in ("", "/") or parsed.query
                or parsed.fragment or parsed.port not in (None,443) or len(token) < 40):
            raise ValueError("Invalid shared storage configuration")
        self.url = url.rstrip("/")
        self.token = token

    def request(self, method, path, data=b"", version=None):
        headers = {"Authorization":"Bearer "+self.token,"Cache-Control":"no-store"}
        if version is not None:
            headers["If-Match"] = str(version)
        try:
            with httpx.Client(trust_env=False,follow_redirects=False,timeout=8) as client:
                r = client.request(method,self.url+"/internal/"+path,headers=headers,content=data)
        except httpx.HTTPError:
            raise RuntimeError("Shared storage unreachable. Check current history before retrying.") from None
        if r.status_code == 409:
            raise ValueError("Concurrent update. Refresh history and retry.")
        if r.status_code == 429:
            try:
                delay=max(1,min(86400,int(r.headers.get("Retry-After","1"))))
            except ValueError:
                delay=1
            raise ValueError(f"Shared rate limit reached; retry after {delay} seconds")
        if r.status_code != 200:
            raise RuntimeError("Shared storage unavailable")
        return r

    def get(self, identifier):
        r=self.request("GET","data/"+identifier)
        version=int(r.headers["X-Version"])
        if version < 0 or (version == 0) != (len(r.content)==0) or len(r.content)>MAX_DB+28:
            raise RuntimeError("Invalid snapshot response")
        return version,r.content

    def put(self, identifier, version, data):
        r=self.request("PUT","data/"+identifier,data,version)
        if int(r.headers["X-Version"]) != version+1:
            raise RuntimeError("Unconfirmed write. Check current history.")

    def admit(self, identifier):
        self.request("POST","admit/"+identifier)


class SharedMemory(PublicMemory):
    def __init__(self, issuer, master, remote):
        # Do not initialise a persistent directory or a disk replica.
        self.issuer=issuer
        self.master=bytes.fromhex(master)
        if len(self.master)!=32:
            raise ValueError("Invalid master key")
        self.remote=remote

    def admit(self,subject):
        self.remote.admit(self._digest("quota",subject))

    def cipher(self,identifier):
        key=hmac.digest(self.master, b"shared-snapshot-v1:"+identifier.encode(),"sha256")
        return AESGCM(key)

    def encode(self,identifier,version,plain):
        nonce=os.urandom(12)
        return nonce+self.cipher(identifier).encrypt(nonce,plain,f"{identifier}:{version}".encode())

    def decode(self,identifier,version,data):
        return self.cipher(identifier).decrypt(data[:12],data[12:],f"{identifier}:{version}".encode())

    @contextmanager
    def open(self,subject,*,read_only=False):
        if not subject:
            raise ValueError("Missing authenticated subject")
        identifier=self._digest("database",subject)
        version,data=self.remote.get(identifier)
        with tempfile.TemporaryDirectory(prefix="smem-") as directory:
            path=Path(directory)/(identifier+".sqlite3")
            if version:
                path.write_bytes(self.decode(identifier,version,data))
                check_db(path)
            local=PublicMemory(directory,self.issuer,self.master.hex())
            with local.open(subject,read_only=read_only) as m:
                yield m
            if not read_only:
                plain=snapshot(path)
                self.remote.put(identifier,version,self.encode(identifier,version+1,plain))


class OriginGuard:
    """Bind the origin to one Worker. OAuth verification stays in the MCP app."""
    def __init__(self, app, store, resource, token):
        if len(token)<40 or not token.isascii() or token==store.remote.token:
            raise ValueError("Distinct origin secret required")
        if store.remote.url + "/mcp" != resource:
            raise ValueError("Storage and canonical OAuth audience disagree")
        self.app=app
        self.token=token.encode()
        self.host=urlsplit(resource).netloc.encode()
        self.store_id=store._digest("store-binding-v1",store.remote.url)

    async def ready(self):
        return True

    async def __call__(self,scope,receive,send):
        from starlette.responses import Response, JSONResponse
        if scope["type"]!="http":
            return await self.app(scope,receive,send)
        if scope["path"]=="/health":
            return await JSONResponse({"status":"ok"})(scope,receive,send)
        headers=dict(scope["headers"])
        if not hmac.compare_digest(headers.get(b"x-smem-origin",b""),self.token):
            return await Response(status_code=403)(scope,receive,send)
        if scope["path"]=="/ready/shared":
            if not await self.ready():
                return await Response(status_code=503,headers={"Cache-Control":"no-store"})(scope,receive,send)
            return await Response(status_code=200,
                                  headers={"X-SMEM-Store":self.store_id,
                                           "Cache-Control":"no-store"})(scope,receive,send)
        headers.pop(b"x-smem-origin",None)
        headers[b"host"]=self.host
        return await self.app(dict(scope,headers=list(headers.items()),scheme="https"),receive,send)
