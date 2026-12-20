from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    import mlx.core as mx
    from mlx_audio.stt.models.cohere_asr_v2.cohere_asr_v2 import Model

MAXIMUM_PHRASES = 13
MAXIMUM_TOKENS = 32


@dataclass
class Encoding:
    model: Model
    audio: np.ndarray
    memory: mx.array
    valid: mx.array


_current: ContextVar[list[Encoding] | None] = ContextVar("hearing", default=None)


@contextmanager
def share_encoding() -> Iterator[None]:
    """Limit reuse of the local acoustic features to one synchronous second hearing."""
    slot: list[Encoding] = []
    token = _current.set(slot)
    try:
        yield
    finally:
        slot.clear()
        _current.reset(token)


def encode_once(model: Model, audio: np.ndarray,
                encoder: Callable[[Model, np.ndarray], Encoding | None] | None = None) -> Encoding | None:
    """Reuse features only for the same model and identical samples in this hearing."""
    slot = _current.get()
    if slot and slot[0].model is model and np.array_equal(slot[0].audio, audio):
        return slot[0]

    encoding = (encoder or _encode)(model, audio)
    if slot is not None and encoding is not None:
        slot[:] = [encoding]
    return encoding


def _encode(model: Model, audio: np.ndarray) -> Encoding | None:
    import mlx.core as mx

    waveform = model._frontend._normalize_waveform(mx.array(audio, dtype=mx.float32))
    if not waveform.size:
        return None
    features, lengths = model._frontend([waveform])
    dtype = model.model["encoder"].subsampler.layers[0].weight.dtype
    encoded, valid, _ = model.encode(features.astype(dtype), lengths)
    memory = model.model["decoder"].proj(encoded)
    return Encoding(model, audio, memory, valid)


def score_phrases(model: Model, audio: np.ndarray, request: tuple[str, list[str]]) -> list[float]:
    """Score complete competing utterances with one local encoder and one causal decoder pass."""
    import mlx.core as mx

    code, phrases = request
    if not 2 <= len(phrases) <= MAXIMUM_PHRASES:
        return []

    prompt = model.prompt_tokens(code, "verbatim")
    end = model.config.eos_token_id
    sequences = [prompt + model._tokenizer.encode(text, add_special_tokens=False).ids + [end] for text in phrases]
    width = max(map(len, sequences))
    if width > MAXIMUM_TOKENS:
        return []

    encoding = encode_once(model, audio)
    if encoding is None:
        return []

    def expand(tensor: mx.array) -> mx.array:
        return mx.broadcast_to(tensor, (len(sequences), *tensor.shape[1:]))

    tokens = mx.array([sequence + [end] * (width - len(sequence)) for sequence in sequences])
    decoder = model.model["decoder"]
    states = decoder(tokens[:, :-1], expand(encoding.memory), expand(encoding.valid), model.make_cache())
    project = decoder.embed_tokens.as_linear if model.config.tie_word_embeddings else model.proj_out
    scores = project(states[:, len(prompt) - 1:]).astype(mx.float32)
    chosen = mx.take_along_axis(scores, tokens[:, len(prompt):, None], axis=-1).squeeze(-1)
    probabilities = (chosen - mx.logsumexp(scores, axis=-1)).tolist()
    return [sum(row[:len(sequence) - len(prompt)]) for row, sequence in zip(probabilities, sequences, strict=True)]
