#!/bin/sh
# Fetch everything the agent needs that is not in the repository: the project's own model
# packs (from a verified release index) and the public models it uses (from Hugging Face).
# Run it once, from the repository's folder, after `uv sync`.
set -e
cd "$(dirname "$0")/../.."
if [ ! -d models/selector ] || [ ! -d models/prefilter ] || [ ! -d models/stt ]; then
  echo "trained models (data/models.release.json) ..."
  .venv/bin/python tools/packaging/install_models.py --download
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
