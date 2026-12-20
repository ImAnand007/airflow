"""A large speech model as the last hearing of a sentence nobody else understood.

Whisper large-v3-turbo (MIT) through MLX. It is slow for this project (about 0.65 s for a short
command on an M3, against 85 ms for an update of the streaming model) and on the owner's 51
recordings it is no better as a first model (47 right, the same as the streaming one). But it
fails on different sentences, and it is told the language instead of guessing it: "abrí Safari",
which both small models hear as "Aurisa Fari", it hears. So it is only asked when the first two
gave something the rules do not recognise as a command, and it is loaded the first time that
happens (about 5 s, 1.6 GB), never before.

    text = transcribe(chunks, "es")
"""
from __future__ import annotations

import sys
import threading
from collections.abc import Callable

from runtime import capacity

from .base import SR
from .local import cached_model

MODEL = "mlx-community/whisper-large-v3-turbo"
# The model is let go after this long without being asked (it holds about 2.4 GB once loaded,
# measured: the agent goes from 4.9 GB to 7.3 GB). On a 16 GB Mac that memory is the browser's.
IDLE_RELEASE_S = 180.0
_LOCK = threading.Lock()
_TIMER: threading.Timer | None = None
_DISABLED_REPORTED = False


def _report_disabled_once() -> None:
    """Say once, on the error stream, that this Mac's memory keeps the stronger model off."""
    global _DISABLED_REPORTED
    if _DISABLED_REPORTED:
        return
    _DISABLED_REPORTED = True
    print("last resort: this Mac's memory keeps the stronger model off (runtime/capacity.py)",
          file=sys.stderr)


def model_name() -> str:
    """Return the configured Whisper repository."""
    from . import config

    return ((config().get("last_resort") or {}).get("model")) or MODEL


def transcribe(chunks: list, lang: str, run=None, *, policy: capacity.Settings | None = None) -> str:
    """The sentence in `chunks` (float32 audio at 16 kHz), heard as the language `lang`.

    Args:
        chunks: the audio heard so far.
        lang: the language to hear it as.
        run: the model's transcribe callable, for tests; the real one when None.
        policy: the memory settings, resolved before loading the real model.
    """
    if policy is None and run is None:
        policy = capacity.settings()

    if policy is not None and not policy.whole_sentence_models:
        with _LOCK:
            _report_disabled_once()
        return ""

    if not chunks:
        return ""

    import numpy as np

    audio = np.concatenate([np.asarray(chunk, dtype=np.float32).reshape(-1) for chunk in chunks])
    if audio.size < SR // 10:
        return ""

    real = run is None
    model = model_name()
    if real:
        from runtime import mem

        model = cached_model(model)
        mem.tune_mlx()
        import mlx_whisper

        run = mlx_whisper.transcribe

    with _LOCK:
        out = run(audio, path_or_hf_repo=model, language=lang, condition_on_previous_text=False, temperature=0.0)
        if real:
            _release_later()

    return str((out or {}).get("text") or "").strip()


def _cancel_release() -> None:
    global _TIMER
    if _TIMER is not None:
        _TIMER.cancel()
        _TIMER = None


def _release_later(
    schedule: Callable[[float, Callable[[], None]], threading.Timer] = threading.Timer,
    release_model: Callable[[], bool] | None = None,
) -> None:
    global _TIMER
    from . import config

    _cancel_release()
    after = float((config().get("last_resort") or {}).get("idle_release_s", IDLE_RELEASE_S))
    if after <= 0:
        return

    def expire() -> None:
        global _TIMER
        with _LOCK:
            if _TIMER is timer:
                _TIMER = None
                (release_model or _let_go)()

    timer = schedule(after, expire)
    _TIMER = timer
    timer.daemon = True
    timer.start()


def release() -> bool:
    """Cancel the current countdown and release the model if it is loaded."""
    with _LOCK:
        _cancel_release()
        return _let_go()


def _let_go() -> bool:
    try:
        import gc

        import mlx.core as mx
        from mlx_whisper.transcribe import ModelHolder
        if ModelHolder.model is None:
            return False
        ModelHolder.model, ModelHolder.model_path = None, None
        gc.collect()
        mx.clear_cache()
        return True
    except Exception:  # noqa: BLE001  not being able to free memory never breaks hearing
        return False
