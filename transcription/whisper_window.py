from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    import numpy as np

MAX_NO_SPEECH = 0.6
MIN_LOG_PROBABILITY = -1.0
MAX_COMPRESSION = 2.4


class Decoded(Protocol):
    language: str
    text: str
    avg_logprob: float
    no_speech_prob: float
    compression_ratio: float
    tokens: list[int]


def verified(result: Decoded, token_limit: int) -> dict[str, str]:
    """Abstain on silence, repetition, weak recognition or a potentially cut-off command."""
    if not (0 <= result.no_speech_prob <= MAX_NO_SPEECH and MIN_LOG_PROBABILITY <= result.avg_logprob <= 0):
        return {}
    if not (0 <= result.compression_ratio <= MAX_COMPRESSION and 0 < len(result.tokens) < token_limit):
        return {}

    return {"language": result.language, "text": result.text}


def recognize(audio: np.ndarray, model_path: str) -> dict:
    """Share the encoder between language detection and decoding for a single window."""
    import mlx.core as mx
    from mlx_whisper.audio import N_FRAMES, N_SAMPLES, log_mel_spectrogram, pad_or_trim
    from mlx_whisper.decoding import decode
    from mlx_whisper.transcribe import ModelHolder, transcribe

    if audio.size > N_SAMPLES:
        return transcribe(audio, path_or_hf_repo=model_path, language=None,
                          condition_on_previous_text=False, temperature=0.0)

    model = ModelHolder.get_model(model_path, mx.float16)
    mel = log_mel_spectrogram(audio, n_mels=model.dims.n_mels, padding=N_SAMPLES)
    segment = pad_or_trim(mel[:-N_FRAMES], N_FRAMES, axis=-2).astype(mx.float16)
    token_limit = model.dims.n_text_ctx // 2
    result = decode(model, segment, language=None, temperature=0.0, sample_len=token_limit)

    return verified(result, token_limit)
