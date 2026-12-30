"""Start one loopback model at a time. Conservative selection; no paid/cloud model."""
from dataclasses import dataclass
from pathlib import Path
import json
import os
import subprocess
import time
import urllib.request

@dataclass(frozen=True)
class Profile:
    alias: str
    path: str
    min_headroom: int
    context: int
    max_tokens: int

BALANCED = Profile("smollm2-360m", "/opt/model/balanced.gguf", 395_000_000, 1024, 160)
LITE = Profile("smollm2-135m", "/opt/model/model.gguf", 215_000_000, 1024, 128)
ROOT = Path("/sys/fs/cgroup")

def memory_headroom(root=ROOT):
    """Return cgroup v2 free bytes (including no speculative cache reclaim)."""
    try:
        cap = (root / "memory.max").read_text().strip()
        if cap == "max":
            return None
        return max(0, int(cap) - int((root / "memory.current").read_text()))
    except (OSError, ValueError):
        return None

def profiles(mode, headroom):
    if mode not in ("auto", "lite"):
        raise ValueError("Invalid SMEM_LOCAL_MODEL_PROFILE")
    if mode == "auto" and headroom is not None and headroom >= BALANCED.min_headroom:
        return (BALANCED, LITE)
    return (LITE,)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def ready():
    try:
        opener = urllib.request.build_opener(NoRedirect(), urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11435/health", timeout=0.5) as response:
            return response.status == 200 and json.loads(response.read(2048)).get("status") == "ok"
    except (OSError, ValueError):
        return False

def stop_model(proc):
    if proc is None:
        return
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)
    else:
        proc.wait(timeout=3)

def command(profile):
    return ["/usr/local/bin/llama-server", "-m", profile.path, "--alias", profile.alias,
            "--host", "127.0.0.1", "--port", "11435", "-c", str(profile.context),
            "-np", "1", "-t", "1", "-tb", "1", "-ngl", "0", "-b", "64", "-ub", "64"]

def start_model(mode=None, measure=memory_headroom, check_ready=ready,
                launch=subprocess.Popen, clock=time.monotonic, sleep=time.sleep):
    mode = mode or os.getenv("SMEM_LOCAL_MODEL_PROFILE", "auto")
    for profile in profiles(mode, measure()):
        available = measure()
        if available is not None and available < profile.min_headroom:
            continue
        proc = None
        usable = False
        try:
            proc = launch(command(profile), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = clock() + 18
            while clock() < deadline and proc.poll() is None:
                free = measure()
                if free is not None and free < 24_000_000:
                    break
                if check_ready():
                    usable = True
                    print("Local model ready:", profile.alias, flush=True)
                    return proc, profile
                sleep(0.25)
        except OSError:
            pass
        finally:
            if not usable:
                stop_model(proc)
    print("Local model unavailable; memory and calculator remain available", flush=True)
    return None, None
