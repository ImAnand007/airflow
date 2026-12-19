"""Merge a PEFT LoRA adapter into its base model and convert the result to MLX (4-bit).

    python -m training.remote.to_mlx out/adapter models/selector [bits, default 4]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile


def main(adapter: str, out: str, bits: str = "4") -> int:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer
    base = json.load(open(os.path.join(adapter, "adapter_config.json")))["base_model_name_or_path"]
    tmp = tempfile.mkdtemp(prefix="merged-")
    try:
        model = PeftModel.from_pretrained(AutoModelForCausalLM.from_pretrained(base, torch_dtype=torch.float16), adapter).merge_and_unload()
        model.save_pretrained(tmp)
        AutoTokenizer.from_pretrained(base).save_pretrained(tmp)
        if os.path.isdir(out):
            shutil.rmtree(out)
        return subprocess.call([sys.executable, "-m", "mlx_lm", "convert", "--hf-path", tmp, "--mlx-path", out, "-q", "--q-bits", bits])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:4]))
