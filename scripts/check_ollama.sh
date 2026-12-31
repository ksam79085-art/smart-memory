#!/bin/bash
# Disposable Linux x86_64 test host only. Never attach the production database.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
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
assert model["digest"].startswith("65ec06548149") and model["details"]["format"]=="gguf"
'
python ollama_validation.py
