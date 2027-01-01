"""Fresh install smoke using exact already installed pinned dependencies."""
import json
import os
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
ROOT=Path(__file__).resolve().parent.parent
class SelfHostTest(unittest.TestCase):
    def test_fresh_install(self):
        with tempfile.TemporaryDirectory(prefix="smem-fresh-") as temp:
            target=Path(temp)/"fresh"
            with socket.socket() as s:
                s.bind(("127.0.0.1",0)); port=s.getsockname()[1]
            cmd=[sys.executable,str(ROOT/"scripts/setup_selfhost.py"),"--directory",str(target),
                 "--issuer","https://issuer.invalid/","--resource","https://resource.invalid/mcp",
                 "--client-id","synthetic-client","--port",str(port)]
            if os.getenv("SMEM_TEST_FRESH_ONLINE")!="1": cmd.append("--offline-system-packages")
            setup=subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=60)
            config=target/"private.json"
            before=config.read_bytes()
            self.assertEqual(stat.S_IMODE(config.stat().st_mode),0o600)
            self.assertEqual(len(bytes.fromhex(json.loads(before)["master_key"])),32)
            self.assertNotIn(json.loads(before)["master_key"],setup.stdout)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True,timeout=15).returncode,0)
            self.assertEqual(config.read_bytes(),before)
            env=os.environ.copy(); env["SMEM_STORAGE_MODE"]="shared-v1"; env["SMEM_ENABLE_VAULT"]="true"
            proc=subprocess.Popen([str(target/".venv/bin/python"),"-I",str(target/"run.py")],stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
            try:
                url=f"http://127.0.0.1:{port}"
                for _ in range(100):
                    try:
                        with urllib.request.urlopen(url+"/health",timeout=.3) as result:
                            self.assertEqual(result.status,200)
                        break
                    except OSError: time.sleep(.1)
                    if proc.poll() is not None: self.fail("Server exited")
                else: self.fail("Server never ready")
                req=urllib.request.Request(url+"/mcp",data=b'{"jsonrpc":"2.0","id":1,"method":"tools/list"}',headers={"Host":"resource.invalid","Accept":"application/json, text/event-stream","Content-Type":"application/json"})
                with self.assertRaises(urllib.error.HTTPError) as error: urllib.request.urlopen(req,timeout=5)
                self.assertEqual(error.exception.code,401)
                with urllib.request.urlopen(url+"/.well-known/oauth-protected-resource/mcp",timeout=5) as result:
                    meta=json.load(result)
                self.assertEqual(meta["resource"],"https://resource.invalid/mcp")
                self.assertEqual(set(meta["scopes_supported"]),{"memory:read","memory:write","memory:delete"})
                self.assertEqual(list((target/"data").iterdir()),[])
            finally:
                proc.terminate(); proc.communicate(timeout=10)
            # Actual fresh copied server with a synthetic signed JWT, no external OAuth.
            check=r"""
import json,time,types,sys
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric import rsa
from starlette.testclient import TestClient
import jwt
root=Path(sys.argv[1]);sys.path.insert(0,str(root))
from app.public_auth import PublicVerifier
from app.public_memory import PublicMemory
from app.public_server import create_app, make_http_app
cfg=json.loads((root/'private.json').read_text())
key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
jwks=types.SimpleNamespace(get_signing_key_from_jwt=lambda t: types.SimpleNamespace(key=key.public_key()))
store=PublicMemory(root/'data',cfg['issuer'],cfg['master_key'])
ver=PublicVerifier(cfg['issuer'],cfg['resource'],cfg['client_id'],jwks)
with TestClient(make_http_app(create_app(cfg['issuer'],cfg['resource'],cfg['client_id'],store,verifier=ver)),base_url='https://resource.invalid') as c:
    now=int(time.time())
    tok=jwt.encode(dict(iss=cfg['issuer'],aud=cfg['resource'],sub='synthetic',iat=now,exp=now+120,azp=cfg['client_id'],scope='memory:read'),key,algorithm='RS256')
    h={'Accept':'application/json, text/event-stream','Authorization':'Bearer '+tok}
    r=c.post('/mcp',headers=h,json=dict(jsonrpc='2.0',id=1,method='tools/list'))
    assert r.status_code==200,r.status_code
    assert len(r.json()['result']['tools'])==26
    r=c.post('/mcp',headers=h,json=dict(jsonrpc='2.0',id=2,method='tools/call',params=dict(name='memory_list',arguments=dict(ns='synthetic-check'))))
    assert r.status_code==200 and not r.json()['result'].get('isError')
"""
            subprocess.run([str(target/".venv/bin/python"),"-I","-c",check,str(target)],check=True,timeout=30,capture_output=True)
if __name__=="__main__": unittest.main(verbosity=2)
