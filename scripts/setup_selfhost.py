#!/usr/bin/env python3
"""Create a NEW isolated Smart Brain 1.9 installation (POSIX / WSL only)."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from urllib.parse import urlsplit
import venv

FILES = ("__init__.py", "_engine.py", "capacity.py", "shared_store.py",
         "public_auth.py", "public_memory.py", "public_server.py", "intelligence.py",
         "workflows.py", "review.py", "insights.py", "dashboard.html")
ROOT = Path(__file__).resolve().parent.parent

def https_url(value, path):
    p = urlsplit(value)
    if (p.scheme != "https" or not p.hostname or p.username or p.password
        or p.query or p.fragment or p.path not in path or not re.fullmatch(r"[A-Za-z0-9.:-]+", p.netloc)
        or any(c.isspace() for c in value)):
        raise ValueError("Use an HTTPS URL with the required path and no credentials or parameters.")
    return value

def client(value):
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,200}", value):
        raise ValueError("Provide a valid registered OAuth client ID (no secret).")
    return value

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--directory", required=True, type=Path, help="New private installation outside the checkout")
    p.add_argument("--issuer", required=True, help="Your HTTPS OAuth issuer root")
    p.add_argument("--resource", required=True, help="Your canonical HTTPS resource including /mcp")
    p.add_argument("--client-id", required=True, help="Your approved primary OAuth client ID")
    p.add_argument("--additional-client", action="append", default=[], help="Explicit additional trusted FULL-access client (repeatable)")
    p.add_argument("--port", type=int, default=8080, help="Loopback listener port; default 8080")
    p.add_argument("--offline-system-packages", action="store_true", help="Use already installed EXACT pinned dependencies; no package download")
    args=p.parse_args()
    if os.name != "posix" or sys.version_info[:2] != (3,12):
        p.error("Use Python 3.12 on Linux, macOS or WSL.")
    try:
        issuer=https_url(args.issuer, ("","/")).rstrip("/")+"/"
        resource=https_url(args.resource, ("/mcp",))
        primary=client(args.client_id)
        extra=list(dict.fromkeys(client(v) for v in args.additional_client if v!=primary))
        if not 1024<=args.port<=65535: raise ValueError("Port must be between 1024 and 65535.")
        target=args.directory.expanduser().resolve()
        if target.is_relative_to(ROOT) or target.is_relative_to(Path("/data")):
            raise ValueError("Choose a fresh private directory outside both the repository and /data.")
        if target.exists(): raise ValueError("Installation directory already exists. Refusing to change it.")
        if not all((ROOT/f).is_file() for f in (*FILES, "public_requirements.txt", "scripts/run_selfhost.py")):
            raise ValueError("Incomplete source archive. Download the full reviewed checkout.")
    except ValueError as e:
        p.error(str(e))
    os.umask(0o077)
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        app=target/"app"; app.mkdir(mode=0o700)
        for f in FILES: shutil.copyfile(ROOT/f,app/f)
        shutil.copyfile(ROOT/"scripts/run_selfhost.py",target/"run.py")
        shutil.copyfile(ROOT/"public_requirements.txt",target/"requirements.txt")
        (target/"data").mkdir(mode=0o700)
        config={"issuer":issuer,"resource":resource,"client_id":primary,"additional_clients":extra,"port":args.port,"master_key":secrets.token_hex(32)}
        with (target/"private.json").open("x",encoding="utf-8") as out: json.dump(config,out)
        venv.EnvBuilder(with_pip=not args.offline_system_packages,system_site_packages=args.offline_system_packages).create(target/".venv")
        python=target/".venv/bin/python"
        clean={k:v for k,v in os.environ.items() if not k.startswith(("SMEM_","PYTHON"))}
        if not args.offline_system_packages:
            subprocess.run([str(python),"-I","-m","pip","--disable-pip-version-check","install","-r",str(target/"requirements.txt")],check=True,env=clean)
        subprocess.run([str(python),"-I",str(target/"run.py"),"--check"],check=True,env=clean)
    except Exception:
        print("Installation incomplete. Inspect the error and retain or remove only this new private directory yourself.",file=sys.stderr)
        raise
    print("Fresh isolated installation created. Start with:")
    import shlex
    print(f"{shlex.quote(str(python))} -I {shlex.quote(str(target/'run.py'))}")
    print("Back up private.json securely with the encrypted data. Never publish it. Only the local loopback listener is enabled.")
if __name__=="__main__":
    main()
