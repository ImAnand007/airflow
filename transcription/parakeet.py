"""Parakeet TDT 0.6B v3 through parakeet-mlx, re-decoding all audio heard on every hop."""
from __future__ import annotations

import gc
import os
import threading

import numpy as np

from .base import SR, Backend
from .bias import BiasedJoint, HotList, apply_hotword_bias, hot_words_for, prepare_hot_list
from .local import is_complete_model_folder, is_hugging_face_offline, resolve_model_source
from .parakeet_stream import _EmptyDecode, _ScreenStream, _Stream as _Stream
from .quantize import quantize_model as _quantize_model
from .langid import preferred
from .scripts import VoiceProfile, apply_script_mask, voice_profile
from .token_index import TokenIndex


def _is_digital_silence(audio: np.ndarray) -> bool:
    """Whether every sample of the audio is exactly zero."""
    return not np.any(audio)


class ParakeetRedecode(Backend):
    name = "parakeet_redecode"

    def __init__(self, model: str, hop_ms: int = 160, max_seconds: float = 20.0, lang: str = "auto",
                 languages: list[str] | None = None, bits: int | None = None, scripts: tuple | None = None,
                 bias: float | None = None):
        from runtime import mem
        mem.tune_mlx()
        import mlx.core as mx
        from parakeet_mlx import from_pretrained
        from parakeet_mlx.audio import get_logmel
        settings = _multilingual_settings()
        default = preferred(languages) if lang == "auto" and languages else lang
        self.profile = voice_profile(settings, lang, default) if scripts is None else VoiceProfile(scripts)
        bits, scripts = _resolve_voice_settings(bits, self.profile.scripts, settings)
        self.default_language = default if default != "auto" else ""
        self.mx, self.get_logmel = mx, get_logmel
        self._model_id, self._bits, self._scripts = model, bits, scripts
        self._bonus = _resolve_bias(bias, settings)
        self._name_bonus = float(settings.get("name_bias", 0))
        self._stop_bonus = float(settings.get("stop_bias", 0))
        self._from_pretrained = from_pretrained
        self._lock = threading.Lock()
        self.model = None
        self.hop = int(SR * hop_ms / 1000)
        self.max_samples = int(SR * max_seconds)
        self.lang, self.languages = lang, languages
        self._hot = hot_words_for(lang, languages) if self._bonus else []
        self.bias_joint: BiasedJoint | None = None
        self._token_index: TokenIndex | None = None
        self.ensure()
        self._decode_with_model(np.zeros(SR // 2, dtype=np.float32))          # warm up

    def _build(self):
        """Load the packed weights when installed, else a local model folder or the published weights."""
        folder = packed_folder(self._bits)
        if folder is not None:
            from . import packed
            model = packed.load(folder, self._bits)
        else:
            source = resolve_model_source(self._model_id, is_offline=is_hugging_face_offline(os.environ))
            model = self._from_pretrained(source)
            _quantize_model(model, self._bits)
        apply_script_mask(model, self._scripts)
        if self.profile.prior and self.profile.penalty:
            apply_script_mask(model, self.profile.prior, self.profile.penalty)
        return model

    def _ensure_locked(self) -> tuple[object, BiasedJoint | None]:
        if self.model is None:
            model = self._build()
            bias = apply_hotword_bias(model, self._hot, self._bonus)
            self._token_index = None if bias is None else bias.token_index
            self.bias_joint = bias
            self.model = model
        return self.model, self.bias_joint

    def ensure(self) -> object:
        """Load the weights if they were let go, and return the model."""
        with self._lock:
            model, _ = self._ensure_locked()
            return model

    def release(self) -> bool:
        """Drop the weights and MLX's cached buffers. False when there was nothing to let go."""
        with self._lock:
            if self.model is None:
                return False
            self.model = None
            self.bias_joint = None
            gc.collect()
            self.mx.clear_cache()
            return True

    def prepare_screen_words(self, words: list[str]) -> HotList | None:
        """The labels on screen as one utterance's hot list; None when the bias is off."""
        index = self._token_index
        if index is None:
            return None

        return prepare_hot_list(words, index.surfaces, self._bonus, index)

    def decode(self, audio: np.ndarray, screen: HotList | None = None):
        """Decode the audio so far; a completely zero window has no words."""
        if _is_digital_silence(audio):
            return _EmptyDecode()

        return self._decode_with_model(audio, screen)

    def _decode_with_model(self, audio: np.ndarray, screen: HotList | None = None) -> object:
        with self._lock:
            model, bias = self._ensure_locked()
        if bias is None:
            return self._generate(model, audio)

        with bias.use_screen(screen):
            return self._generate(model, audio)

    def _generate(self, model: object, audio: np.ndarray) -> object:
        mel = self.get_logmel(self.mx.array(audio), model.preprocessor_config)
        if isinstance(getattr(model, "joint", None), BiasedJoint) and getattr(model, "max_symbols", None):
            from parakeet_mlx.parakeet import ParakeetTDT

            if isinstance(model, ParakeetTDT):
                from .greedy import decode

                return decode(model, mel)
        return model.generate(mel)[0]

    def retry_stop(self, audio: np.ndarray, words: tuple[str, ...]) -> str:
        """Favour stop words on the same audio without changing normal command recognition."""
        index = self._token_index
        if index is None or self._stop_bonus <= 0:
            return ""

        hints = prepare_hot_list(list(words), index.surfaces, self._stop_bonus, index)
        if hints is None:
            return ""

        return self.decode(audio, hints).text.strip()

    def retry_names(self, chunks: list, names: list[str]) -> str:
        """Re-decode short utterances with a temporary vocabulary of plausible names."""
        index = self._token_index
        if not chunks or not names or index is None or self._name_bonus <= 0:
            return ""
        if sum(map(len, chunks)) > self.max_samples:
            return ""
        hints = prepare_hot_list(names, index.surfaces, self._name_bonus, index)
        if hints is None:
            return ""

        audio = np.concatenate(chunks).astype(np.float32, copy=False)
        return self.decode(audio, hints).text.strip()

    def stream(self) -> _ScreenStream:
        """Open an unfiltered stream for stop detection or raw transcription."""
        return _ScreenStream(self)

    def command_stream(self) -> _ScreenStream:
        """Open the stream used for a normal voice command."""
        return _ScreenStream(self, should_suppress_stationary_noise=True)


def packed_folder(bits: int) -> str | None:
    """The installed speech pack when complete and packed at `bits`; None means use the published model."""
    if bits <= 0:
        return None
    from runtime import models
    folder = models.path("stt")
    if not folder or not is_complete_model_folder(folder):
        return None
    from . import packed
    marker = packed.read_marker(folder)
    if not isinstance(marker, dict) or marker.get("bits") != bits:
        return None
    return folder


def _multilingual_settings() -> dict:
    """The `multilingual` block of data/stt.yaml, read through the package to avoid an import cycle."""
    import transcription
    return transcription.config().get("multilingual") or {}


def _resolve_voice_settings(bits: int | None, scripts: tuple | None, settings: dict) -> tuple[int, tuple]:
    """The effective bits and scripts: an explicit argument wins, a missing one comes from the settings."""
    if bits is None:
        bits = int(settings.get("bits", 0))
    if scripts is None:
        scripts = tuple(settings.get("scripts") or ())
    return bits, tuple(scripts)


def _resolve_bias(bias: float | None, settings: dict) -> float:
    """The hot-word bonus: an explicit argument wins, a missing one comes from the settings."""
    return float(bias if bias is not None else settings.get("bias", 0) or 0)
