"""Start one loopback model at a time. Conservative selection; no paid/cloud model."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import hmac
import json
import os
import re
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
    sha256_env: str

BALANCED = Profile("smollm2-360m", "/opt/model/balanced.gguf", 395_000_000, 1024, 160,
                   "SMEM_LOCAL_MODEL_SHA256_BALANCED")
# The official 360M GGUF is Q8 (~386 MB). Keep a safer headroom
# gate independent of the pre-existing Q4 balanced auto profile.
BALANCED_Q8 = Profile("smollm2-360m", "/opt/model/balanced.gguf", 600_000_000, 1024, 160,
                      "SMEM_LOCAL_MODEL_SHA256_BALANCED")
COMPACT = Profile("smollm2-360m", "/opt/model/compact.gguf", 350_000_000, 1024, 128,
                  "SMEM_COMPACT_SHA256")
LITE = Profile("smollm2-135m", "/opt/model/model.gguf", 215_000_000, 1024, 128,
               "SMEM_LOCAL_MODEL_SHA256")
QWEN_SMALL = Profile("qwen2.5-0.5b", "/opt/model/qwen.gguf", 320_000_000, 1536, 96,
                     "SMEM_LOCAL_MODEL_SHA256")
ROOT = Path("/sys/fs/cgroup")
# The pinned upstream CPU archive requires shared libraries and backend plugins
# alongside the executable. Retain the old standalone path for compatible builds.
BUNDLED_LLAMA_SERVER = Path("/usr/local/lib/smartbrain-llama/llama-server")
LLAMA_SERVER = BUNDLED_LLAMA_SERVER if BUNDLED_LLAMA_SERVER.is_file() else Path("/usr/local/bin/llama-server")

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
    if mode == "qwen-small":
        return (QWEN_SMALL,)
    if mode not in ("auto", "lite", "balanced-q8", "compact-q4"):
        raise ValueError("Invalid SMEM_LOCAL_MODEL_PROFILE")
    if mode == "compact-q4":
        return (COMPACT,)
    if mode == "balanced-q8":
        return (BALANCED_Q8,)
    if mode == "auto" and headroom is not None and headroom >= BALANCED.min_headroom:
        return (BALANCED, LITE)
    return (LITE,)

def verify_file(path, expected):
    expected = expected.strip().lower()
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        return False
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        return False
    digest = hashlib.sha256()
    try:
        with path.open("rb") as model:
            for block in iter(lambda: model.read(1024 * 1024), b""):
                digest.update(block)
    except OSError:
        return False
    return hmac.compare_digest(digest.hexdigest(), expected)

def verify_profile(profile):
    expected = os.getenv(profile.sha256_env, "")
    if profile == COMPACT and not expected:
        # Produced from the pinned upstream Q8 by the verified image build.
        manifest = Path("/opt/model/compact.sha256")
        if manifest.is_symlink():
            return False
        try:
            expected = manifest.read_text(encoding="ascii").strip()
        except (OSError, UnicodeError):
            return False
    return verify_file(profile.path, expected)

def verify_llama_server():
    return verify_file(LLAMA_SERVER, os.getenv("SMEM_LLAMA_SERVER_SHA256", ""))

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
    return [str(LLAMA_SERVER), "-m", profile.path, "--alias", profile.alias,
            "--host", "127.0.0.1", "--port", "11435", "-c", str(profile.context),
            "-np", "1", "-t", "1", "-tb", "1", "-ngl", "0", "-b", "64", "-ub", "64"]

def start_model(mode=None, measure=memory_headroom, check_ready=ready,
                launch=subprocess.Popen, clock=time.monotonic, sleep=time.sleep,
                verify=verify_profile, verify_server=verify_llama_server):
    mode = mode or os.getenv("SMEM_LOCAL_MODEL_PROFILE", "auto")
    if not verify_server():
        print("Local model server missing or SHA-256 verification failed", flush=True)
        return None, None
    for profile in profiles(mode, measure()):
        available = measure()
        if available is not None and available < profile.min_headroom:
            continue
        if not verify(profile):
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
