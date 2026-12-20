from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    from mlx_audio.stt.models.cohere_asr_v2.cohere_asr_v2 import Model

MAXIMUM_PHRASES = 13
MAXIMUM_TOKENS = 32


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

    waveform = model._frontend._normalize_waveform(mx.array(audio, dtype=mx.float32))
    if not waveform.size:
        return []
    features, lengths = model._frontend([waveform])
    dtype = model.model["encoder"].subsampler.layers[0].weight.dtype
    encoded, valid, _ = model.encode(features.astype(dtype), lengths)
    memory = model.model["decoder"].proj(encoded)

    def expand(tensor: mx.array) -> mx.array:
        return mx.broadcast_to(tensor, (len(sequences), *tensor.shape[1:]))

    tokens = mx.array([sequence + [end] * (width - len(sequence)) for sequence in sequences])
    logits = model.decode(tokens[:, :-1], expand(memory), expand(valid), model.make_cache())
    scores = logits[:, len(prompt) - 1:].astype(mx.float32)
    chosen = mx.take_along_axis(scores, tokens[:, len(prompt):, None], axis=-1).squeeze(-1)
    probabilities = (chosen - mx.logsumexp(scores, axis=-1)).tolist()
    return [sum(row[:len(sequence) - len(prompt)]) for row, sequence in zip(probabilities, sequences, strict=True)]
