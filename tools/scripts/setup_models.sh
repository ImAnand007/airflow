#!/bin/sh
# Fetch everything the agent needs that is not in the repository: the project's own model
# packs (from a verified release index) and the public models it uses (from Hugging Face).
# Run it once, from the repository's folder, after `uv sync`.
set -e
cd "$(dirname "$0")/../.."

install_packs() {
  echo "trained models (data/models.release.json) ..."
  if ! .venv/bin/python tools/packaging/install_models.py --download; then
    echo "the trained model packs were not installed: see documentation/SETUP.md" >&2
    exit 1
  fi
}

reject_symlink() {
  echo "$1 is a symbolic link; refusing to use it" >&2
  exit 1
}

if [ -L models ]; then
  reject_symlink models
fi
if [ -e models ] && [ ! -d models ]; then
  echo "models is not a directory; refusing to use it" >&2
  exit 1
fi

missing=0
for name in selector prefilter stt; do
  folder="models/$name"
  if [ -L "$folder" ]; then
    reject_symlink "$folder"
  fi
  if [ ! -e "$folder" ]; then
    missing=1
    continue
  fi
  if [ ! -d "$folder" ]; then
    echo "$folder is not a directory; refusing to use it" >&2
    exit 1
  fi
  links=$(find "$folder" -type l -print)
  if [ -n "$links" ]; then
    echo "$folder contains a nested symbolic link: $links; refusing to use it" >&2
    exit 1
  fi
  if [ -z "$(ls -A "$folder")" ]; then
    missing=1
    continue
  fi
  if [ -n "$(find "$folder" -type f -name '*.part' -print)" ]; then
    echo "$folder is a partial model pack; refusing to overwrite or skip it" >&2
    exit 1
  fi
  weights=$(find "$folder" -type f -size +0c \( -iname '*.safetensors' -o -iname '*.npz' \
    -o -iname '*.bin' -o -iname '*.pt' -o -iname '*.pth' -o -iname '*.ckpt' \
    -o -iname '*.gguf' -o -iname '*.onnx' \) -print)
  if [ -z "$weights" ]; then
    echo "$folder is a metadata-only or partial model pack; refusing to overwrite or skip it" >&2
    exit 1
  fi
done

if [ "$missing" -eq 1 ] || [ -f data/models.release.json ]; then
  install_packs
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
