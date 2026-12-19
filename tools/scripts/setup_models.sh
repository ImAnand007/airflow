#!/bin/sh
# Fetch everything the agent needs that is not in the repository: the two models trained for
# this project (from the repository's own release) and the public models it uses (from
# Hugging Face). Run it once, from the repository's folder, after `uv sync`.
set -e
cd "$(dirname "$0")/../.."
mkdir -p models
if [ ! -d models/selector ] || [ ! -d models/prefilter ]; then
  echo "trained models (release models-v1) ..."
  gh release download models-v1 --dir models --clobber
  for f in models/*.tgz; do tar -xzf "$f" -C models && rm "$f"; done
fi
echo "public models (Hugging Face) ..."
.venv/bin/python - <<'PY'
import yaml
from huggingface_hub import snapshot_download
from runtime import lang as L
from runtime.vision import settings as vision_settings
names = {yaml.safe_load(open("data/stt.yaml", encoding="utf-8"))["multilingual"]["model"],
         vision_settings()["pointer_model"]}
for code in L.available():
    names.add(L.load(code).stt["model"])
for name in sorted(names):
    print("  ", name)
    snapshot_download(name)
PY
echo "done. Check the setup with: .venv/bin/python -m runtime --doctor"
