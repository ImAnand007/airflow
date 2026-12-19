"""The prefilter's small encoder on MLX: the multilingual-e5-small weights read from safetensors
and run with mlx.core, so the shortlist needs no torch. A pack written in 8 bits (`quantization`
in config.json, tools/scripts/pack_models.py) is restored to 32 bits when it is loaded, so the
pass that follows is the same.

The selector shortlists a screen by embedding its labels and the command and ranking by cosine
similarity (action/prefilter.py). This is the embedding part: the same BERT forward pass
(embeddings, twelve layers of attention and feed forward, mean pooled over the attention mask and
normalised), on MLX's default device.

MLX keeps one copy of the weights for the processor and the graphics processor, so there is no
device to pick here: data/fast.yaml's `memory.prefilter_device` still chooses where the torch
fallback (action/torch_encoder.py) runs. Measured on the held-out screens, the shortlist is the
same (mean top-32 overlap 0.991, the rest are ties at the cutoff) and the largest cosine
difference is 6e-8 (float32, the weights are read as float32 either way). A screen of 531 labels
takes 669 ms against torch's 894 ms on the processor and the process holds 1153 MB against
921 MB, so the encoder is faster and a little heavier; loading it takes 313 ms against 3021 ms.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np

from .embedding_batches import EmbeddingBatch, plan_embedding_batches

MAX_TOKENS = 48
PAD_TOKEN = "<pad>"
UNKNOWN_PAD_ID = 0
BLOCKED_ATTENTION = -1e9
GELU_SCALE = 1.0 / math.sqrt(2.0)


class MlxEncoder:
    name = "mlx"

    def __init__(self, folder: str):
        """Load the weights and the tokenizer of the model in `folder`.

        Args:
            folder: a folder with config.json, model.safetensors and tokenizer.json.
        """
        import mlx.core as mx
        self.mx = mx
        self.config = _read_json(os.path.join(folder, "config.json"))
        self.hidden_size = int(self.config["hidden_size"])
        self.heads = int(self.config["num_attention_heads"])
        self.head_dim = self.hidden_size // self.heads
        self.layer_count = int(self.config["num_hidden_layers"])
        self.epsilon = float(self.config["layer_norm_eps"])
        self.weights = _read_weights(mx, os.path.join(folder, "model.safetensors"), self.config.get("quantization"))
        self.tokenizer = _read_tokenizer(os.path.join(folder, "tokenizer.json"))

    def embed(self, texts: list[str], prefix: str = "") -> np.ndarray:
        """One unit vector per text, the prefix glued in front of each (e5 takes "query: " or
        "passage: ")."""
        if not texts:
            return np.zeros((0, self.hidden_size), dtype=np.float32)
        encoded = self.tokenizer.encode_batch([prefix + text for text in texts])
        pooled = self._forward_batches(encoded)
        self.mx.eval(pooled)
        return np.array(pooled)

    def _forward_batches(self, encoded):
        batches = plan_embedding_batches([entry.attention_mask for entry in encoded])
        if len(batches) == 1:
            ids, mask = self._batch_arrays(encoded, batches[0])
            return self._forward(ids, mask)

        outputs = []
        positions = []
        for batch in batches:
            ids, mask = self._batch_arrays(encoded, batch)
            outputs.append(self._forward(ids, mask))
            positions.extend(batch.indices)

        inverse = [0] * len(encoded)
        for position, original_index in enumerate(positions):
            inverse[original_index] = position

        combined = self.mx.concatenate(outputs, axis=0)
        return self.mx.take(combined, self.mx.array(inverse, dtype=self.mx.int32), axis=0)

    def _batch_arrays(self, encoded, batch: EmbeddingBatch):
        rows = [encoded[index] for index in batch.indices]
        ids = [row.ids if len(row.ids) == batch.width else row.ids[:batch.width] for row in rows]
        masks = [row.attention_mask if len(row.attention_mask) == batch.width
                 else row.attention_mask[:batch.width] for row in rows]
        return (self.mx.array(ids, dtype=self.mx.int32), self.mx.array(masks, dtype=self.mx.float32))

    def _forward(self, ids, mask):
        mx = self.mx
        weights = self.weights
        length = ids.shape[1]
        hidden = weights["embeddings.word_embeddings.weight"][ids]
        hidden = hidden + weights["embeddings.token_type_embeddings.weight"][0]
        hidden = hidden + weights["embeddings.position_embeddings.weight"][:length]
        hidden = self._norm(hidden, "embeddings.LayerNorm")

        blocked = (1.0 - mask)[:, None, None, :] * BLOCKED_ATTENTION
        for layer in range(self.layer_count):
            hidden = self._attention(hidden, blocked, f"encoder.layer.{layer}.attention")
            hidden = self._feed_forward(hidden, f"encoder.layer.{layer}")

        weights_sum = mask[..., None]
        pooled = (hidden * weights_sum).sum(1) / weights_sum.sum(1)
        norm = mx.sqrt(mx.sum(pooled * pooled, axis=-1, keepdims=True))
        return pooled / norm

    def _attention(self, hidden, blocked, prefix):
        batch, length = hidden.shape[0], hidden.shape[1]
        query = self._split(self._project(hidden, prefix + ".self.query"))
        key = self._split(self._project(hidden, prefix + ".self.key"))
        value = self._split(self._project(hidden, prefix + ".self.value"))
        scores = (query @ key.transpose(0, 1, 3, 2)) / math.sqrt(self.head_dim) + blocked
        context = (self._softmax(scores) @ value).transpose(0, 2, 1, 3).reshape(batch, length, -1)
        projected = self._project(context, prefix + ".output.dense")
        return self._norm(hidden + projected, prefix + ".output.LayerNorm")

    def _feed_forward(self, hidden, prefix):
        inner = self._gelu(self._project(hidden, prefix + ".intermediate.dense"))
        return self._norm(hidden + self._project(inner, prefix + ".output.dense"), prefix + ".output.LayerNorm")

    def _split(self, tensor):
        batch, length, _ = tensor.shape
        return tensor.reshape(batch, length, self.heads, self.head_dim).transpose(0, 2, 1, 3)

    def _project(self, hidden, name):
        return hidden @ self.weights[name + ".weight"].T + self.weights[name + ".bias"]

    def _norm(self, hidden, name):
        mx = self.mx
        mean = mx.mean(hidden, axis=-1, keepdims=True)
        variance = mx.var(hidden, axis=-1, keepdims=True)
        scaled = (hidden - mean) / mx.sqrt(variance + self.epsilon)
        return scaled * self.weights[name + ".weight"] + self.weights[name + ".bias"]

    def _gelu(self, tensor):
        return 0.5 * tensor * (1.0 + self.mx.erf(tensor * GELU_SCALE))

    def _softmax(self, scores):
        mx = self.mx
        shifted = scores - mx.max(scores, axis=-1, keepdims=True)
        exponent = mx.exp(shifted)
        return exponent / mx.sum(exponent, axis=-1, keepdims=True)


def _read_json(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _read_weights(mx, path: str, quantization: dict | None = None) -> dict:
    """The encoder's weights as float32, dequantizing the packed tensor first when the file is a
    quantized one (a `quantization` block in config.json)."""
    from safetensors import safe_open
    with safe_open(path, "numpy") as handle:
        raw = {name: np.asarray(handle.get_tensor(name)) for name in handle.keys()}
    if not quantization:
        return {name: mx.array(value, dtype=mx.float32) for name, value in raw.items()}
    return _dequantized(mx, raw, int(quantization["group_size"]), int(quantization["bits"]))


def _dequantized(mx, raw: dict, group_size: int, bits: int) -> dict:
    """A quantized tensor is a packed weight next to its `scales` and `biases`; anything without
    them (a LayerNorm) is read as it is."""
    out = {}
    for name, value in raw.items():
        if name.endswith(".scales") or name.endswith(".biases"):
            continue
        scales = raw.get(name + ".scales")
        if scales is None:
            out[name] = mx.array(value, dtype=mx.float32)
            continue
        biases = raw[name + ".biases"]
        restored = mx.dequantize(mx.array(value), mx.array(scales), mx.array(biases), group_size=group_size, bits=bits)
        out[name] = restored.astype(mx.float32)
    return out


def _read_tokenizer(path: str):
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(path)
    tokenizer.enable_truncation(max_length=MAX_TOKENS)
    tokenizer.enable_padding(pad_id=_pad_id(tokenizer), pad_token=PAD_TOKEN)
    return tokenizer


def _pad_id(tokenizer) -> int:
    found = tokenizer.token_to_id(PAD_TOKEN)
    return UNKNOWN_PAD_ID if found is None else int(found)
