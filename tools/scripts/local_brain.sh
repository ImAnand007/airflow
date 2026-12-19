#!/bin/sh
# Start the local brain: llama.cpp's server with Qwen3.5-2B (Apache 2.0) on port 8177.
# The runtime talks to it with --brain local. Needs `brew install llama.cpp`.
set -e
cd "$(dirname "$0")/../.."
M=models/Qwen3.5-2B-Q4_K_M.gguf
mkdir -p models
[ -f "$M" ] || curl -L --fail -C - -o "$M" "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf"
exec llama-server -m "$M" --host 127.0.0.1 --port 8177 -ngl 99 -c 12288 --reasoning-budget 0 --parallel 1
