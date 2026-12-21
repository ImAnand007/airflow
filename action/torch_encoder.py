"""The prefilter's encoder on torch: kept only as the fallback for a machine with torch and no MLX.

It loads multilingual-e5-small through transformers and pools its last hidden state over the
attention mask, exactly as the prefilter always did. A runtime that has MLX never reaches this
module (action/mlx_encoder.py), so the product does not need torch installed.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

BATCH = 128
MAX_TOKENS = 48


def _is_packed(folder: str) -> bool:
    """Whether the weights in `folder` are packed for MLX (action/mlx_encoder.py), which this
    encoder cannot read."""
    try:
        with open(os.path.join(folder, "config.json"), encoding="utf-8") as handle:
            return bool((json.load(handle) or {}).get("quantization"))
    except (OSError, ValueError):
        return False


def _available_device(torch_module: object, requested: str) -> str:
    """The requested device when torch can run there, else the processor.

    Args:
        torch_module: the imported torch module.
        requested: "cpu", "mps" or "cuda" from data/fast.yaml's `memory.prefilter_device`.

    Returns:
        The device to load the encoder on.
    """
    if requested == "cpu":
        return "cpu"

    if requested == "mps":
        return "mps" if torch_module.backends.mps.is_available() else "cpu"

    if requested == "cuda":
        return "cuda" if _cuda_available(torch_module) else "cpu"

    return "cpu"


def _cuda_available(torch_module: object) -> bool:
    """Whether torch can run on a CUDA device; Windows asks its device selector."""
    if sys.platform == "win32":
        from runtime.host.windows.device import has_cuda
        return has_cuda(torch_module)

    return bool(torch_module.cuda.is_available())


class TorchEncoder:
    name = "torch"

    def __init__(self, folder: str, device: str = "cpu"):
        """Load the model in `folder` on `device` when torch can run there, else the processor."""
        if _is_packed(folder):
            raise RuntimeError(f"{folder}: the prefilter is packed for MLX and this machine has no MLX to read it")
        import torch
        from transformers import AutoModel, AutoTokenizer
        self.torch = torch
        self.device = _available_device(torch, device)
        self.tokenizer = AutoTokenizer.from_pretrained(folder)
        self.net = AutoModel.from_pretrained(folder).eval().to(self.device)
        self.hidden_size = int(self.net.config.hidden_size)

    def embed(self, texts: list[str], prefix: str = "") -> np.ndarray:
        """One unit vector per text, the prefix glued in front of each ("query: " or "passage: ")."""
        if not texts:
            return np.zeros((0, self.hidden_size), dtype=np.float32)
        torch = self.torch
        out = []
        with torch.no_grad():
            for index in range(0, len(texts), BATCH):
                batch = self.tokenizer([prefix + text for text in texts[index:index + BATCH]], padding=True,
                                       truncation=True, max_length=MAX_TOKENS,
                                       return_tensors="pt").to(self.device)
                hidden = self.net(**batch).last_hidden_state
                mask = batch["attention_mask"][..., None]
                pooled = (hidden * mask).sum(1) / mask.sum(1)
                out.append(torch.nn.functional.normalize(pooled, dim=-1).cpu().numpy())
        return np.concatenate(out)
