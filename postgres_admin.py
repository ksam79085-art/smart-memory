"""Explicit offline-only PostgreSQL initialization, verified import and reverse export."""
import argparse
import os
from pathlib import Path
import tempfile
from .postgres_store import PostgresSnapshots,binding_for,postgres_memory
from .shared_store import check_db
from .snapshot_admin import export,import_verified

def export_current(store, target, backup_key):
    # Both origins must be quiesced first. Holding the central control lock
    # prevents this snapshot from racing the adapter's writers.
    with tempfile.TemporaryDirectory(prefix="smem-pg-recovery-") as tmp:
        root=Path(tmp)
        with store.remote._tx() as db:
            db.execute("SELECT singleton FROM smem_shared.control WHERE singleton FOR SHARE")
            rows=db.execute("SELECT identifier,version,ciphertext FROM smem_shared.snapshots ORDER BY identifier").fetchall()
            for identifier,version,cipher in rows:
                path=root/(identifier+".sqlite3")
                path.write_bytes(store.decode(identifier,version,bytes(cipher)))
                check_db(path)
        return export(root,target,backup_key)

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["init","seed","export"])
    p.add_argument("--archive",type=Path)
    a=p.parse_args()
    if os.environ.get("SMEM_WRITES_FROZEN")!="true":
        p.error("Freeze all origin writes and verify isolated environment first")
    issuer=os.environ["SMEM_OAUTH_ISSUER"].rstrip("/")+"/"
    master=os.environ["SMEM_PUBLIC_MASTER_KEY"]
    store_id=os.environ["SMEM_PG_STORE_ID"]
    if a.action=="init":
        # The explicit owner DSN is a one-shot local operator secret, never a service env.
        PostgresSnapshots(os.environ["SMEM_PG_ADMIN_DSN"],binding_for(issuer,master,store_id),initialize=True)
        print("Initialized isolated store; no existing row overwritten")
        return
    if not a.archive:
        p.error("--archive required")
    store=postgres_memory(issuer,master,store_id,os.environ["SMEM_PG_DSN"])
    key=os.environ["SMEM_BACKUP_KEY"].encode("ascii")
    if a.action=="seed":
        print(import_verified(a.archive,key,store))
    else:
        print(export_current(store,a.archive,key))

if __name__=="__main__":
    main()
