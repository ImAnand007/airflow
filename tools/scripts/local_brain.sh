#!/bin/sh
# Start the local brain: llama.cpp's server on port 8177, where the runtime looks for it with --brain local or
# with the Local account. Needs `brew install llama.cpp`.
#   tools/scripts/local_brain.sh                  Qwen3.5-2B (Apache 2.0), downloaded the first time
#   tools/scripts/local_brain.sh path/model.gguf  a model you already have
# A draft model beside it (a .gguf with "draft" in its name) lets the server write faster.
set -e
MODEL=$1
if [ -z "$MODEL" ]; then
  cd "$(dirname "$0")/../.."
  MODEL=models/Qwen3.5-2B-Q4_K_M.gguf
  mkdir -p models
  [ -f "$MODEL" ] || curl -L --fail -C - -o "$MODEL" "https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf"
fi
[ -f "$MODEL" ] || { echo "no model at $MODEL" >&2; exit 1; }

# The kinds of draft model this server knows, and the longest one the file's name tells.
draft_kind() {
  name=$(basename "$1" | tr '[:upper:]' '[:lower:]')
  llama-server --help 2>&1 | grep -e '--spec-type' | grep -o 'draft-[a-z0-9]*' | while read -r kind; do
    case "$name" in *"${kind#draft-}"*) echo "$kind" ;; esac
  done | awk 'length > length(longest) { longest = $0 } END { print longest }'
}

# Little or no thinking is asked for in the model's own template. A budget of zero is not the same: it ends each
# thought at once, and a model that always thinks then opens another one without end.
THINKING='{"enable_thinking":false,"reasoning_effort":"low"}'
set -- -m "$MODEL" --host 127.0.0.1 --port 8177 -ngl 99 -c 12288 --chat-template-kwargs "$THINKING" --parallel 1
DRAFT=$(find "$(dirname "$MODEL")" -maxdepth 1 -iname '*draft*.gguf' ! -path "$MODEL" | sort | head -n 1)
if [ -n "$DRAFT" ]; then
  KIND=$(draft_kind "$DRAFT")
  set -- "$@" -md "$DRAFT" --spec-type "${KIND:-draft-simple}"
fi
exec llama-server "$@"
