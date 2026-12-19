"""The project's own models as a light build fetches them: `dist/models/<name>/...` and the list
of those files (`data/models.lock.json`: sizes and SHA-256).

    python tools/scripts/pack_models.py            # then put dist/models where data/models.yaml's base_url points

Three artifacts:
- The prefilter's weights are written in 8 bits: the file on disk is 133 MB against the 235 MB of
  the half-precision one, and the answers are the same (measured 17 Dec 2026 on 150 held-out
  commands per language: the selector's exact match is 94.0% (es) / 89.3% (en) with either file
  and no case is lost, the largest cosine difference over 1383 real labels is 3.6e-4). They are
  read back as 32 bits, so memory and speed do not change.
- The selector is quantized when it is trained (`training/remote/to_mlx.py`) and is copied as it is.
- The speech model (Parakeet TDT 0.6B v3) is packed once with its Linear layers in 8 bits
  (transcription/packed.py) instead of downloading the published 2.3 GB and reducing them after
  loading on every start. Its source is the published model the Hugging Face cache already has,
  named by data/stt.yaml; nothing is downloaded here (`--stt-source` overrides it, `--no-stt`
  leaves it out).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
MODELS = ("selector", "prefilter")
PREFILTER_BITS = 8
PREFILTER_GROUP_SIZE = 64
WEIGHTS_FILE = "model.safetensors"
CONFIG_FILE = "config.json"
TOKENIZER_FILES = ("tokenizer.json", "tokenizer_config.json")
REPORT_FILE = "report.json"
STT = "stt"
STT_BITS = 8


def _pack_prefilter(source: str, destination: str, bits: int) -> None:
    """Write the encoder at `source` with every Linear weight and embedding in `bits`, plus the
    `quantization` block the loader reads (action/mlx_encoder.py). LayerNorms are copied as
    they are."""
    import mlx.core as mx
    import numpy as np
    from safetensors import safe_open
    from safetensors.numpy import save_file
    with safe_open(os.path.join(source, WEIGHTS_FILE), "numpy") as handle:
        weights = {name: np.asarray(handle.get_tensor(name)) for name in handle.keys()}

    packed = {}
    for name, value in weights.items():
        if value.ndim != 2 or value.shape[-1] % PREFILTER_GROUP_SIZE:
            packed[name] = value
            continue
        weight, scales, biases = mx.quantize(mx.array(value), group_size=PREFILTER_GROUP_SIZE, bits=bits)
        packed[name] = np.asarray(weight)
        packed[name + ".scales"] = np.asarray(scales)
        packed[name + ".biases"] = np.asarray(biases)

    os.makedirs(destination, exist_ok=True)
    save_file(packed, os.path.join(destination, WEIGHTS_FILE), metadata={"format": "pt"})
    config = json.load(open(os.path.join(source, CONFIG_FILE), encoding="utf-8"))
    config["quantization"] = {"group_size": PREFILTER_GROUP_SIZE, "bits": bits, "mode": "affine"}
    with open(os.path.join(destination, CONFIG_FILE), "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2)

    for name in TOKENIZER_FILES:
        shutil.copy2(os.path.join(source, name), os.path.join(destination, name))


def _copy_model(source: str, destination: str) -> None:
    os.makedirs(destination, exist_ok=True)
    for base, _directories, files in os.walk(source):
        for name in files:
            if name.startswith(".") or name == REPORT_FILE:       # a training report is not part of the model
                continue
            target = os.path.join(destination, os.path.relpath(os.path.join(base, name), source))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copy2(os.path.join(base, name), target)


def stt_source(repo: str | None = None) -> str | None:
    """The published speech weights on this machine as a folder: the multilingual model
    data/stt.yaml names. Nothing is fetched here; None when the cache does not have them."""
    try:
        from huggingface_hub import snapshot_download
        if repo is None:
            import transcription
            repo = transcription.config()["multilingual"]["model"]
        return snapshot_download(repo, local_files_only=True)
    except Exception:  # noqa: BLE001  no source is not a reason not to pack the other models
        return None


def pack(root: str = ROOT, out: str | None = None, stt_source_path: str | None = None,
         stt_bits: int = STT_BITS, pack_stt=None, pack_prefilter=None) -> dict:
    from runtime import models
    out = out or os.path.join(root, "dist", "models")
    folders = {}
    for name in MODELS:
        source = os.path.join(root, "models", name)
        if not os.path.isdir(source):
            continue
        destination = os.path.join(out, name)
        if os.path.isdir(destination):
            shutil.rmtree(destination)
        if name == "prefilter":
            (pack_prefilter or _pack_prefilter)(source, destination, PREFILTER_BITS)
        else:
            _copy_model(source, destination)
        folders[name] = destination
    if stt_source_path:
        destination = os.path.join(out, STT)
        if os.path.isdir(destination):
            shutil.rmtree(destination)
        pack_stt = pack_stt or _pack_stt
        pack_stt(stt_source_path, destination, stt_bits)
        folders[STT] = destination
    return models.write_lock(folders, os.path.join(root, "data", "models.lock.json"))


def _pack_stt(source: str, destination: str, bits: int) -> None:
    from transcription.packed import pack as pack_quantized
    pack_quantized(source, destination, bits)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python tools/scripts/pack_models.py")
    ap.add_argument("--out", default=None, help="where to write the folder to publish (default: dist/models)")
    ap.add_argument("--stt-source", default=None, help="the published speech weights as a folder "
                    "(default: the model data/stt.yaml names, from the cache)")
    ap.add_argument("--no-stt", action="store_true", help="pack only the selector and its prefilter")
    a = ap.parse_args(argv)
    source = None if a.no_stt else (a.stt_source or stt_source())
    data = pack(out=a.out, stt_source_path=source)
    if not data["models"]:
        print("no models in models/: nothing packed", file=sys.stderr)
        return 1
    for name, m in data["models"].items():
        print(f"{name:10} {m['bytes'] / 1e6:7.0f} MB in {len(m['files'])} files")
    print(f"{'in all':10} {sum(m['bytes'] for m in data['models'].values()) / 1e6:7.0f} MB   -> data/models.lock.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
