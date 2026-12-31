"""Integration suite: disposable PostgreSQL, two origins, signed synthetic JWTs."""
import os
import pathlib
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import psycopg
from starlette.testclient import TestClient
import test_public_release as base
import test_mcp_surface as smoke
from public_smem.postgres_store import PostgresSnapshots, binding_for, postgres_memory
from public_smem.public_server import create_app,make_http_app

ADMIN=os.environ.get("SMEM_TEST_PG_ADMIN","")
RUNTIME=os.environ.get("SMEM_TEST_PG_RUNTIME","")
ISSUER="https://issuer.example/"
MASTER="ab"*32
STORE_ID="e82ac980-8589-4ca1-9766-0047542c7994"

@unittest.skipUnless(ADMIN and RUNTIME,"Disposable PostgreSQL fixture required")
class PostgresIntegration(unittest.TestCase):
    token,rpc,call,ok=(
        getattr(base.PublicTests,n) for n in ("token","rpc","call","ok"))
    @classmethod
    def setUpClass(cls):
        # Refuse a non-loopback DSN before any schema operation.
        for dsn in (ADMIN,RUNTIME):
            opts=psycopg.conninfo.conninfo_to_dict(dsn)
            if opts.get("host") not in ("localhost","127.0.0.1") or opts.get("dbname")!="smem_ci" or opts.get("sslmode")!="disable":
                raise RuntimeError("Refuse non-disposable database")
        with psycopg.connect(ADMIN,autocommit=True) as db:
            db.execute(pathlib.Path(__file__).with_name("supabase_schema.sql").read_text())
            db.execute("CREATE ROLE smem_ci_runtime LOGIN PASSWORD 'synthetic-only'")
            db.execute("GRANT smem_runtime TO smem_ci_runtime")
        PostgresSnapshots(ADMIN,binding_for(ISSUER,MASTER,STORE_ID),allow_local_test=True,initialize=True)

    def setUp(self):
        with psycopg.connect(ADMIN) as db:
            db.execute("TRUNCATE smem_shared.snapshots,smem_shared.subject_rate")
            db.execute("UPDATE smem_shared.control SET global_tokens=120, rate_at=extract(epoch from clock_timestamp()),snapshot_count=0,total_bytes=0")
        base.PublicTests.setUp(self)
        self.left=postgres_memory(self.issuer,MASTER,STORE_ID,RUNTIME,allow_local_test=True)
        self.right=postgres_memory(self.issuer,MASTER,STORE_ID,RUNTIME,allow_local_test=True)
        self.client=TestClient(make_http_app(create_app(self.issuer,self.resource,"review-client",
                            self.left,self.verifier)),base_url="https://testserver")
        self.client.__enter__()
        self.addCleanup(self.client.__exit__,None,None,None)
        self.other=TestClient(make_http_app(create_app(self.issuer,self.resource,"review-client",
                            self.right,self.verifier)),base_url="https://testserver")
        self.other.__enter__()
        self.addCleanup(self.other.__exit__,None,None,None)

    def test_two_origins_share_update_history_delete_and_isolation(self):
        a=self.token(sub="alice")
        mid=self.ok("memory_remember",{"text":"synthetic blue","ns":"demo"},a)["id"]
        first=self.client
        self.client=self.other
        self.assertEqual(self.ok("memory_list",{"ns":"demo"},a)["memories"][0]["id"],mid)
        self.assertEqual(self.ok("memory_list",{"ns":"demo"},self.token(sub="bob"))["total"],0)
        change=self.ok("memory_update",{"id":mid,"text":"synthetic green","ns":"demo"},a)["id"]
        self.client=first
        self.assertEqual(len(self.ok("memory_history",{"id":change,"ns":"demo"},a)["history"]),2)
        self.assertTrue(self.call("memory_remember",{"text":"denied"},self.token(sub="alice",scope="memory:read"))["isError"])
        self.assertEqual(self.rpc("tools/list",token=self.token(azp="other")).status_code,401)
        self.assertEqual(self.rpc("tools/list",token=self.token(aud="https://wrong.example")).status_code,401)
        self.client=self.other
        prev=self.ok("memory_delete",{"id":change,"ns":"demo","preview":True},a)
        self.assertTrue(self.ok("memory_delete",{"id":change,"ns":"demo","expected_current_id":prev["current_id"]},a)["deleted"])
        self.client=first
        self.assertEqual(self.ok("memory_list",{"ns":"demo"},a)["total"],0)
        self.assertEqual(self.ok("memory_history",{"id":change,"ns":"demo"},a)["history"],[])

    def test_all_26_tools_actual_shared_postgres(self):
        self.assertEqual(len(smoke.MCPSurfaceSmoke.exercise(self,"full-surface")),26)

    def test_cas_and_ciphertext_binding(self):
        ident=self.left._digest("database","fixture")
        # Encrypted bytes are opaque to the transport. Race two writes at v0.
        data1=self.left.encode(ident,1,b"synthetic one")
        data2=self.right.encode(ident,1,b"synthetic two")
        def write(remote,data):
            try: remote.put(ident,0,data); return True
            except ValueError: return False
        with ThreadPoolExecutor(max_workers=2) as pool:
            a=pool.submit(write,self.left.remote,data1)
            b=pool.submit(write,self.right.remote,data2)
            self.assertEqual(sum([a.result(),b.result()]),1)
        version,enc=self.left.remote.get(ident)
        self.assertEqual(version,1)
        self.assertIn(self.right.decode(ident,version,enc),(b"synthetic one",b"synthetic two"))
        self.assertNotIn(b"synthetic",enc)
        with self.assertRaises(RuntimeError):
            postgres_memory(ISSUER,"cd"*32,STORE_ID,RUNTIME,allow_local_test=True)
        with self.assertRaises(RuntimeError):
            postgres_memory("https://other.example/",MASTER,STORE_ID,RUNTIME,allow_local_test=True)
        with self.assertRaises(ValueError):
            PostgresSnapshots(RUNTIME,binding_for(ISSUER,MASTER,STORE_ID))
        with self.assertRaises(Exception):
            self.right.decode(self.right._digest("database","other"),version,enc)

    def test_shared_rate_prevents_replica_bypass(self):
        # First 40 admitted, alternating replicas; 41st is denied across both.
        ident=self.left._digest("quota","same")
        for n in range(40):
            (self.left if n%2 else self.right).remote.admit(ident)
        for remote in (self.left.remote,self.right.remote):
            with self.assertRaisesRegex(ValueError,"Shared rate limit"):
                remote.admit(ident)
        # Rate authority is independent from a different user's identity.
        self.right.remote.admit(self.right._digest("quota","another"))

    def test_runtime_lacks_ddl_or_binding_update(self):
        for q in ("CREATE TABLE smem_shared.illegal(x int)",
                  "UPDATE smem_shared.control SET binding=repeat('a',64)",
                  "DELETE FROM smem_shared.control"):
            with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                with psycopg.connect(RUNTIME) as db:
                    db.execute(q)

    def test_capacity_and_fail_closed_no_local_fallback(self):
        ident=self.left._digest("database","one")
        with psycopg.connect(ADMIN) as db:
            db.execute("UPDATE smem_shared.control SET snapshot_count=100 WHERE singleton")
        with self.assertRaisesRegex(ValueError,"capacity"):
            self.left.remote.put(ident,0,b"x"*29)
        self.assertEqual(self.right.remote.get(ident),(0,b""))
        # Missing authority must never be mistaken for a new empty database.
        with psycopg.connect(ADMIN) as db:
            db.execute("DELETE FROM smem_shared.control")
        with self.assertRaisesRegex(RuntimeError,"uninitialized"):
            self.right.remote.get(ident)
        with psycopg.connect(ADMIN) as db:
            db.execute("INSERT INTO smem_shared.control(singleton,binding,global_tokens,rate_at) VALUES(true,%s,120,extract(epoch from clock_timestamp()))",
                       (binding_for(ISSUER,MASTER,STORE_ID),))

    def test_global_budget_atomic_across_origins(self):
        with psycopg.connect(ADMIN) as db:
            db.execute("UPDATE smem_shared.control SET global_tokens=3,rate_at=extract(epoch from clock_timestamp()) WHERE singleton")
        def admit(n):
            store=self.left if n%2 else self.right
            try:
                store.remote.admit(store._digest("quota","concurrent"+str(n)))
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            accepted=list(pool.map(admit,range(10)))
        self.assertEqual(sum(accepted),3,accepted)

    def test_offline_migration_and_reverse_backup_real_postgres(self):
        import tempfile
        from pathlib import Path
        from cryptography.fernet import Fernet
        from public_smem.public_memory import PublicMemory
        from public_smem.intelligence import Book,Details
        from public_smem.snapshot_admin import export,restore,import_verified
        from public_smem.postgres_admin import export_current
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            local=PublicMemory(root/"source",ISSUER,MASTER)
            with local.open("alice") as m,m._conn:
                mid=Book(m,"demo").save("Migrated synthetic","fact",Details())["id"]
            key=Fernet.generate_key()
            archive=root/"archive"
            counts=export(local.root,archive,key)
            self.assertEqual(counts,{"databases":1,"records":1})
            for _ in range(2):
                self.assertEqual(import_verified(archive,key,self.left),counts)
            self.client=self.other
            self.assertEqual(self.ok("memory_list",{"ns":"demo"},self.token(sub="alice"))["memories"][0]["id"],mid)
            update=self.ok("memory_update",{"id":mid,"text":"Post-cutover new","ns":"demo"},self.token(sub="alice"))["id"]
            with self.assertRaises(RuntimeError):
                import_verified(archive,key,self.left)
            new_archive=root/"latest"
            self.assertEqual(export_current(self.right,new_archive,key),{"databases":1,"records":2})
            target=root/"rollback"
            self.assertEqual(restore(new_archive,target,key),{"databases":1,"records":2})
            restored=PublicMemory(target,ISSUER,MASTER)
            with restored.open("alice",read_only=True) as m:
                self.assertEqual(m.list_namespace("demo")["memories"][0]["id"],update)

    def test_vercel_asgi_wrapper_with_real_postgres_and_disposable_tokens(self):
        from datetime import datetime,timedelta,timezone
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes,serialization
        from cryptography.x509.oid import NameOID
        from public_smem.public_auth import PublicVerifier
        from vercel_app import build_app,staging_config
        import ssl
        name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"synthetic-local-ca")])
        now=datetime.now(timezone.utc)
        ca=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(
            self.key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(
            now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1)).add_extension(
            x509.BasicConstraints(ca=True,path_length=None),critical=True).sign(self.key,hashes.SHA256()
            ).public_bytes(serialization.Encoding.PEM).decode("ascii")
        def env(resource):
            return {"SMEM_VERCEL_TEST_ONLY":"true","SMEM_STORAGE_MODE":"postgres-v1",
                    "SMEM_MIGRATION_VERIFIED":"true","SMEM_PUBLIC_RESOURCE":resource,
                    "SMEM_OAUTH_ISSUER":self.issuer,"SMEM_OAUTH_CLIENT_ID":"review-client",
                    "SMEM_PUBLIC_MASTER_KEY":MASTER,"SMEM_PG_STORE_ID":STORE_ID,
                    "SMEM_PG_DSN":"postgresql://synthetic:fake@aws-test-us-east-1.pooler.supabase.com:6543/postgres?sslmode=verify-full",
                    "SMEM_PG_CA_PEM":ca}
        left_url="https://personal-left.vercel.app"
        right_url="https://personal-right.vercel.app"
        def verify(issuer,resource,client):
            return PublicVerifier(issuer,resource,client,self.verifier.jwks)
        def factory(store):
            def open_store(issuer,master,store_id,dsn):
                opts=psycopg.conninfo.conninfo_to_dict(dsn)
                self.assertEqual(opts["sslmode"],"verify-full")
                self.assertTrue(pathlib.Path(opts["sslrootcert"]).is_file())
                self.assertEqual(pathlib.Path(opts["sslrootcert"]).stat().st_mode & 0o777,0o600)
                return store # actual disposable PostgreSQL, not fake storage
            return open_store
        for bad in ({},dict(env(left_url+"/mcp"),SMEM_MIGRATION_VERIFIED="false"),
                    dict(env(left_url+"/mcp"),SMEM_STORAGE_MODE="local"),
                    dict(env(left_url+"/mcp"),SMEM_PG_ADMIN_DSN="not-real"),
                    dict(env(left_url+"/mcp"),SMEM_PG_DSN="postgresql://bad@127.0.0.1:5432/postgres?sslmode=disable"),
                    dict(env(left_url+"/mcp"),SMEM_PUBLIC_RESOURCE="https://production.example/mcp")):
            with self.assertRaises(RuntimeError): staging_config(bad)
        with TestClient(build_app(env=env(left_url+"/mcp"),store_factory=factory(self.left),verifier_factory=verify),base_url=left_url) as a, \
             TestClient(build_app(env=env(right_url+"/mcp"),store_factory=factory(self.right),verifier_factory=verify),base_url=right_url) as b:
            self.client=a
            self.resource=left_url+"/mcp"
            for path in ("/health","/.well-known/oauth-protected-resource/mcp"):
                response=a.get(path)
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.headers.get("cache-control"),"no-store")
            meta=a.get("/.well-known/oauth-protected-resource/mcp").json()
            self.assertEqual(meta["resource"],self.resource)
            self.assertEqual(self.rpc("tools/list").status_code,401)
            self.assertEqual(len(smoke.MCPSurfaceSmoke.exercise(self,"vercel-all-26")),26)
            first=self.ok("memory_remember",{"text":"synthetic shared Vercel note"},self.token(sub="vercel-user"))
            self.client=b
            self.assertEqual(self.rpc("tools/list",token=self.token(sub="vercel-user")).status_code,401)
            self.resource=right_url+"/mcp"
            token=self.token(sub="vercel-user")
            self.assertEqual(self.ok("memory_list",token=token)["memories"][0]["id"],first["id"])
            self.assertEqual(self.ok("memory_list",token=self.token(sub="other-user"))["total"],0)
            self.assertTrue(self.call("memory_remember",{"text":"denied"},self.token(sub="vercel-user",scope="memory:read"))["isError"])
            self.assertEqual(b.get("/docs").status_code,404)
