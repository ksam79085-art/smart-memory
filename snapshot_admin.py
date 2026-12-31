"""Offline encrypted backup, restore drill and create-only migration. No HTTP admin API."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from cryptography.fernet import Fernet
from .shared_store import SharedMemory, SnapshotClient, check_db, snapshot

NAME = re.compile(r"[0-9a-f]{64}\.sqlite3")


def files(root):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Expected a real database directory")
    entries=sorted(root.glob("*.sqlite3"))
    if any(not NAME.fullmatch(p.name) or p.is_symlink() or not p.is_file() for p in entries):
        raise ValueError("Unexpected database name or symlink")
    return entries


def export(root, folder, key):
    if not root.is_dir() or folder.resolve().is_relative_to(root.resolve()):
        raise ValueError("Use a separate mounted destination")
    entries=files(root)
    if not entries:
        raise ValueError("No databases found. Check the source mount.")
    folder.mkdir(mode=0o700,exist_ok=False)
    box=Fernet(key)
    manifest={}
    for path in entries:
        data=snapshot(path)
        manifest[path.name]=hashlib.sha256(data).hexdigest()
        (folder/(path.name+".enc")).write_bytes(box.encrypt(data))
    if entries!=files(root):
        raise RuntimeError("Account set changed, quiesce writes first")
    (folder/"manifest.enc").write_bytes(box.encrypt(json.dumps(manifest,sort_keys=True).encode()))
    with tempfile.TemporaryDirectory() as tmp:
        return restore(folder,Path(tmp)/"drill",key)


def restore(folder, target, key):
    box=Fernet(key)
    manifest=json.loads(box.decrypt((folder/"manifest.enc").read_bytes()))
    if not manifest or not all(NAME.fullmatch(k) for k in manifest):
        raise ValueError("Invalid backup manifest")
    if target.exists() or target.is_symlink():
        raise ValueError("Restore requires an absent destination")
    count=0
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        restored=Path(temp)/"verified"
        restored.mkdir(mode=0o700)
        for name,digest in manifest.items():
            raw=box.decrypt((folder/(name+".enc")).read_bytes())
            if hashlib.sha256(raw).hexdigest()!=digest:
                raise ValueError("Invalid database digest")
            dest=restored/name
            dest.write_bytes(raw)
            dest.chmod(0o600)
            count+=check_db(dest)
        restored.rename(target)
    return {"databases":len(manifest),"records":count}


def import_verified(folder, key, store):
    # Only while BOTH origins have writes disabled. Idempotent after interruption.
    with tempfile.TemporaryDirectory() as temp:
        source=Path(temp)/"drill"
        counts=restore(folder,source,key)
        for path in files(source):
            identifier=path.stem
            original=path.read_bytes()
            version,encrypted=store.remote.get(identifier)
            if version==0:
                store.remote.put(identifier,0,store.encode(identifier,1,original))
                version,encrypted=store.remote.get(identifier)
            if version!=1 or store.decode(identifier,version,encrypted)!=original:
                raise RuntimeError("Remote copy differs. Stop migration and keep live writes disabled.")
        return counts


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["backup","restore","seed"])
    parser.add_argument("archive",type=Path)
    parser.add_argument("--directory",type=Path)
    args=parser.parse_args()
    key=os.environ["SMEM_BACKUP_KEY"].encode("ascii")
    if args.action in ("backup","seed") and os.getenv("SMEM_WRITES_FROZEN")!="true":
        parser.error("Stop writes first and confirm with SMEM_WRITES_FROZEN=true")
    if args.action!="seed" and not args.directory:
        parser.error("--directory required")
    if args.action=="backup":
        print(export(args.directory,args.archive,key))
    elif args.action=="restore":
        print(restore(args.archive,args.directory,key))
    else:
        remote=SnapshotClient(os.environ["SMEM_SHARED_URL"],os.environ["SMEM_STORE_TOKEN"])
        store=SharedMemory(os.environ["SMEM_OAUTH_ISSUER"].rstrip("/")+"/",
                           os.environ["SMEM_PUBLIC_MASTER_KEY"],remote)
        print(import_verified(args.archive,key,store))
        print("STORE_ID",store._digest("store-binding-v1",remote.url))


if __name__=="__main__":
    main()
