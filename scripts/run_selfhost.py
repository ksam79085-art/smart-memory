"""Start isolated local storage using the existing authenticated public MCP app."""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import stat
import sys

ROOT=Path(__file__).resolve().parent
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    # Never inherit production variables, shared-store settings, or model keys.
    for k in list(os.environ):
        if k.startswith(("SMEM_","OLLAMA_","OPENAI_API_KEY","GEMINI_API_KEY")):
            os.environ.pop(k,None)
    config=ROOT/"private.json"
    if ROOT.is_symlink() or config.is_symlink() or stat.S_IMODE(config.stat().st_mode)&0o077 or stat.S_IMODE(ROOT.stat().st_mode)&0o077:
        raise SystemExit("Installation and private config must be owner-only.")
    cfg=json.loads(config.read_text(encoding="utf-8"))
    for line in (ROOT/"requirements.txt").read_text().splitlines():
        if not line.strip() or line.lstrip().startswith("#"): continue
        name, expected=line.split("==")
        if importlib.metadata.version(name.split("[")[0])!=expected:
            raise SystemExit("Dependency version mismatch: "+name)
    sys.path.insert(0,str(ROOT))
    from app.public_memory import PublicMemory
    from app.public_server import create_app, make_http_app
    import uvicorn
    store=PublicMemory(ROOT/"data",cfg["issuer"],cfg["master_key"])
    app=make_http_app(create_app(cfg["issuer"],cfg["resource"],cfg["client_id"],store,client_ids=cfg["additional_clients"]))
    if args.check:
        # Construction validates the store and OAuth settings.
        assert (ROOT/"data").is_dir()
        print("Pinned dependencies, isolated storage and OAuth resource configuration checked.")
        return
    uvicorn.run(app,host="127.0.0.1",port=cfg["port"],access_log=False,proxy_headers=False)
if __name__=="__main__":
    main()
