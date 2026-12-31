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
fetch 'https://huggingface.co/HuggingFaceTB/SmolLM2-360M-Instruct-GGUF/resolve/593b5a2e04c8f3e4ee880263f93e0bd2901ad47f/smollm2-360m-instruct-q8_0.gguf' '48ab3034d0dd401fbc721eb1df3217902fee7dab9078992d66431f09b7750201' 'model-assets/model.gguf'
