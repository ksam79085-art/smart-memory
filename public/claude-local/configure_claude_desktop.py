"""Merge one private local connector into existing Claude Desktop config."""
import argparse,json,os,shutil,sys,tempfile
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--data",type=Path,required=True)
    a=p.parse_args()
    config=a.config
    if not all(x.is_absolute() for x in (config,a.source,a.data)):
        p.error("All paths must be absolute")
    launcher=Path(__file__).resolve().with_name("claude_desktop_local.py")
    if not launcher.is_file() or not (a.source/"public_server.py").is_file():
        p.error("Missing launcher or tagged source")
    if config.is_symlink() or config.name!="claude_desktop_config.json":
        p.error("Unexpected Claude config path")
    raw=config.read_text(encoding="utf-8-sig") if config.exists() else None
    obj=json.loads(raw) if raw is not None else {}
    if not isinstance(obj,dict) or not isinstance(obj.setdefault("mcpServers",{}),dict):
        p.error("Invalid existing config; no change made")
    name="smart-brain-local"
    new={"command":sys.executable,"args":[str(launcher),"--source",str(a.source.resolve()),"--data",str(a.data)]}
    if name in obj["mcpServers"]:
        if obj["mcpServers"][name]==new:
            print("Already configured; no change made")
            return
        p.error("Connector already exists with other settings; no change made")
    obj["mcpServers"][name]=new
    config.parent.mkdir(parents=True,exist_ok=True)
    if raw is not None:
        with config.with_name(config.name+".smart-brain-backup").open("x",encoding="utf-8") as backup:
            backup.write(raw)
    fd,tmp=tempfile.mkstemp(prefix=config.name+".",dir=config.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            json.dump(obj,out,indent=2,ensure_ascii=False)
            out.write("\n")
        os.replace(tmp,config)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    print("Added only smart-brain-local. Fully quit and restart Claude Desktop.")
if __name__=="__main__": main()
