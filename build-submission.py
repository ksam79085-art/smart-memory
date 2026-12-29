"""Assemble a minimal upload ZIP only AFTER manually verified public release URLs and demo."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile,ZIP_DEFLATED
import struct
P=Path(__file__).resolve().parent
a=argparse.ArgumentParser()
for x in ["issuer","client-id","website","support","privacy","terms","demo","icon"]:
    a.add_argument("--"+x,required=True)
a.add_argument("--verified",action="store_true",help="Confirm actual OAuth, tool scan, links, icon, demo and legal text have been verified")
a.add_argument("--output",default="smart-brain-2-1-submission.zip")
x=a.parse_args()
if not x.verified: a.error("Verify actual deployment and public review materials first")
def https(u):
    p=urlsplit(u)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.query or p.fragment or "<" in u or "example." in p.hostname or "localhost" in p.hostname:
        a.error("Require real HTTPS URLs without credentials, query or fragment")
    return u
from re import fullmatch
if not fullmatch(r"[A-Za-z0-9_-]{5,256}",x.client_id): a.error("Actual public client ID required")
issuer=https(x.issuer).rstrip("/")+"/"
icon=Path(x.icon).read_bytes()
if len(icon)>5*1024*1024 or len(icon)<33 or icon[:8]!=b"\x89PNG\r\n\x1a\n" or icon[12:16]!=b"IHDR":
    a.error("Provide actual square PNG <=5 MiB")
w,h=struct.unpack(">II",icon[16:24])
if w!=h or not 256<=w<=4096: a.error("Square PNG 256–4096px required")
p=json.loads((P/"plugin.draft.json").read_text())
ext=p["extensions"]["com.openai"]
for k,v in {"websiteURL":x.website,"supportURL":x.support,"privacyPolicyURL":x.privacy,"termsOfServiceURL":x.terms}.items():
    ext["interface"][k]=https(v)
ext["review"]["demo_recording_url"]=https(x.demo)
# No commerce fields invented: declare No in the portal.
m=json.loads((P/"mcp.example.json").read_text())
auth=m["mcpServers"]["smart-brain"]["extensions"]["com.openai"]["auth"]
auth.update(authorizationUrl=issuer+"authorize",tokenUrl=issuer+"oauth/token",authorizationServerBase=issuer)
auth["client"]["clientId"]=x.client_id
out=Path(x.output)
if out.exists(): a.error("Output already exists; pick a new filename")
with ZipFile(out,"x",ZIP_DEFLATED) as z:
    z.writestr("plugin.json",json.dumps(p,indent=2))
    z.writestr("mcp.json",json.dumps(m,indent=2))
    z.writestr("assets/icon.png",icon)
print("Draft upload ZIP assembled:",out)
print("Do not submit until portal validation succeeds. No credentials or account binding included.")
