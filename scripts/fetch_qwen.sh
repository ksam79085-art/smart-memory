#!/bin/sh
# Public, pinned CPU-only model artifacts. No API key or authenticated download.
set -eu
cd "$(dirname "$0")/.."
mkdir -p model-assets
fetch() {
  url=$1
  hash=$2
  dest=$3
  if [ -f "$dest" ] && printf '%s  %s\n' "$hash" "$dest" | sha256sum -c - >/dev/null 2>&1; then
    printf 'Verified existing %s\n' "$dest"
    return
  fi
  tmp=$(mktemp "${dest}.download.XXXXXX")
  trap 'rm -f "$tmp"' EXIT HUP INT TERM
  curl --fail --location --silent --show-error --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 300 --retry 1 "$url" --output "$tmp"
  printf '%s  %s\n' "$hash" "$tmp" | sha256sum -c -
  mv "$tmp" "$dest"
  trap - EXIT HUP INT TERM
}
fetch 'https://github.com/ggml-org/llama.cpp/releases/download/b13852/llama-b13852-bin-ubuntu-x64.tar.gz' '62927c0cfcea705df8f2186c2ccf180957b825a90ab811f158c3c24f7a341894' 'model-assets/llama-runtime.tar.gz'
fetch 'https://registry.ollama.ai/v2/library/qwen2.5/blobs/sha256:c5396e06af294bd101b30dce59131a76d2b773e76950acc870eda801d3ab0515' 'c5396e06af294bd101b30dce59131a76d2b773e76950acc870eda801d3ab0515' 'model-assets/model.gguf'
