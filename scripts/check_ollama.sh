#!/bin/bash
# Disposable Linux x86_64 test host only. Never attach the production database.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
original_home="$HOME"
pid=
cleanup() {
  if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi
  rm -rf "$tmp"
}
trap cleanup EXIT
export HOME="$tmp" OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1
export OLLAMA_MODELS="$tmp/models" SMEM_LOCAL_BACKEND=ollama
if curl -sS --max-time 2 http://127.0.0.1:11434/api/version >/dev/null 2>&1; then
  echo "Use a clean runner with port 11434 free"; exit 1
fi
curl -fsSL --proto '=https' --proto-redir '=https' --max-time 360 --retry 1 \
  https://github.com/ollama/ollama/releases/download/v0.40.26/ollama-linux-amd64.tar.zst -o "$tmp/ollama.tar.zst"
echo "af4d3fd9162092b20626fcf1c28903d45fffe4b32a58a10343121467122a802d  $tmp/ollama.tar.zst" | sha256sum -c -
tar --zstd -xf "$tmp/ollama.tar.zst" -C "$tmp" --exclude='*cuda*' --exclude='*rocm*'
"$tmp/bin/ollama" serve >"$tmp/server.log" 2>&1 &
pid=$!
for i in {1..30}; do
  kill -0 "$pid"
  if curl -fsS http://127.0.0.1:11434/api/version; then break; fi
  sleep 1
done
kill -0 "$pid"
"$tmp/bin/ollama" pull qwen2.5:1.5b >"$tmp/pull.log" 2>&1 || { tail -c 600 "$tmp/pull.log"; exit 1; }
curl -fsS http://127.0.0.1:11434/api/tags | python -c '
import json,sys
model=next(m for m in json.load(sys.stdin)["models"] if m["name"]=="qwen2.5:1.5b")
print("Ollama model digest",model["digest"])
assert model["digest"]=="65ec06548149b04c096a120e4a6da9d4017ea809c91734ea5631e89f96ddc57b" and model["details"]["format"]=="gguf"
'
python ollama_validation.py

# Resource qualification only. Record failures distinctly from acceptance above.
"$tmp/bin/ollama" pull qwen2.5:0.5b >"$tmp/small.log" 2>&1 || { tail -c 600 "$tmp/small.log"; exit 1; }
curl -fsS http://127.0.0.1:11434/api/tags | python -c '
import json,sys
m=next(m for m in json.load(sys.stdin)["models"] if m["name"]=="qwen2.5:0.5b")
print("Compact digest",m["digest"])
assert m["digest"].startswith("a8b0c5157701") and m["details"]["format"]=="gguf"
'
kill "$pid"; wait "$pid" || true; pid=
export HOME="$original_home"
docker build -f Dockerfile.public -t smem:qualification .
for model in qwen2.5:1.5b qwen2.5:0.5b; do
  echo "Testing $model at 500000000 bytes with no swap and one CPU"
  if timeout 150 docker run --rm --network none --memory 500000000 --memory-swap 500000000 --cpus 1 \
    -v "$PWD:/src:ro" -v "$tmp:/runtime:ro" -w /src \
    -e SMEM_LOCAL_BACKEND=ollama -e SMEM_OLLAMA_MODEL="$model" -e PYTHONDONTWRITEBYTECODE=1 \
    -e OLLAMA_HOST=127.0.0.1:11434 -e OLLAMA_MODELS=/runtime/models -e OLLAMA_CONTEXT_LENGTH=2048 \
    -e OLLAMA_NUM_PARALLEL=1 -e OLLAMA_NO_CLOUD=1 --entrypoint sh smem:qualification -ec '
      /runtime/bin/ollama serve >/tmp/ollama.log 2>&1 &
      pid=$!
      sleep 2
      trap "cat /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.events; tail -12 /tmp/ollama.log" EXIT
      kill -0 "$pid"
      python ollama_validation.py
      grep -qx "oom_kill 0" /sys/fs/cgroup/memory.events
    '; then
    echo "RESOURCE_CHECK $model PASS"
  else
    echo "::warning::RESOURCE_CHECK $model FAILED. Do not deploy this profile at 500 MB."
  fi
done
