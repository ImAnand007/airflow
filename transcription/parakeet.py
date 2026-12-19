"""One multilingual model: Parakeet TDT 0.6B v3 (CC BY 4.0) through parakeet-mlx (Apache 2.0).

Streaming by re-decoding: every `hop_ms` the whole audio heard so far is decoded again on the
GPU (70-100 ms for up to 2.5 s on an M3 Pro). The same idea as Earlybird's `ParakeetRedecode`
baseline. Word confidence is the product of the token confidences.
"""
from __future__ import annotations

import gc
import os
import threading
import time
from dataclasses import dataclass, field

import numpy as np

from . import langid
from .base import SR, Backend, Update
from .bias import BiasedJoint, HotList, apply_hotword_bias, hot_words_for
from .local import is_complete_model_folder, is_hugging_face_offline, resolve_model_source
from .quantize import quantize_model as _quantize_model
from .scripts import apply_script_mask


def _is_digital_silence(audio: np.ndarray) -> bool:
    """Whether every sample of the audio is exactly zero."""
    return not np.any(audio)


@dataclass
class _EmptyDecode:
    text: str = ""
    sentences: list = field(default_factory=list)

    @property
    def tokens(self) -> list:
        """No tokens are heard in digital silence."""
        return []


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
        bits, scripts = _resolve_voice_settings(bits, scripts, settings)
        self.mx, self.get_logmel = mx, get_logmel
        self._model_id, self._bits, self._scripts = model, bits, scripts
        self._bonus = _resolve_bias(bias, settings)
        self._from_pretrained = from_pretrained
        self._lock = threading.Lock()
        self.model = None
        self.hop = int(SR * hop_ms / 1000)
        self.max_samples = int(SR * max_seconds)
        self.lang, self.languages = lang, languages
        self._hot = hot_words_for(lang, languages) if self._bonus else []
        self.bias_joint: BiasedJoint | None = None
        self.ensure()
        self._decode_with_model(np.zeros(SR // 2, dtype=np.float32))          # warm up

    def _build(self):
        """Load the packed weights when installed, else a local model folder or the published weights."""
        folder = packed_folder(self._bits)
        if folder is not None:
            from . import packed
            model = packed.load(folder, self._bits)
        else:
            source = resolve_model_source(
                self._model_id,
                is_offline=is_hugging_face_offline(os.environ),
            )
            model = self._from_pretrained(source)
            _quantize_model(model, self._bits)
        apply_script_mask(model, self._scripts)
        self.bias_joint = apply_hotword_bias(model, self._hot, self._bonus)
        return model

    def ensure(self):
        """Load the weights if they were let go, and return the model."""
        with self._lock:
            if self.model is None:
                self.model = self._build()
            return self.model

    def release(self) -> bool:
        """Drop the weights and MLX's cached buffers. False when there was nothing to let go."""
        with self._lock:
            if self.model is None:
                return False
            self.model = None
            gc.collect()
            self.mx.clear_cache()
            return True

    def prepare_screen_words(self, words: list[str]) -> HotList | None:
        """The labels on screen as one utterance's hot list; None when the bias is off."""
        return None if self.bias_joint is None else self.bias_joint.prepare(words)

    def decode(self, audio: np.ndarray, screen: HotList | None = None):
        """Decode the audio so far; a completely zero window has no words."""
        if _is_digital_silence(audio):
            return _EmptyDecode()

        return self._decode_with_model(audio, screen)

    def _decode_with_model(self, audio: np.ndarray, screen: HotList | None = None):
        model = self.ensure()
        if self.bias_joint is not None:
            self.bias_joint.reset(screen)
        mel = self.get_logmel(self.mx.array(audio), model.preprocessor_config)
        return model.generate(mel)[0]

    def stream(self):
        return _ScreenStream(self)


class _Stream:
    """Re-decode the audio heard so far on every hop.

    The rolling buffer is capped at `max_seconds`, but the hop test counts absolute samples
    (`total`), never the buffer length: once the buffer is full its length stops growing and a
    length-based test would freeze the stream. Audio that leaves the buffer keeps its decoded
    words as a committed prefix, so a later update is the prefix joined to the re-decode.
    """
    def __init__(self, b: ParakeetRedecode):
        if b.max_samples <= 0:
            raise ValueError("max_samples must be positive")

        self.b = b
        self.audio = np.zeros(0, dtype=np.float32)
        self.start = 0                 # absolute sample index of audio[0]
        self.total = 0                 # absolute samples received, == start + len(audio)
        self.decoded_at = 0            # absolute samples covered by the last decode
        self.seq = 0
        self.committed: list[list] = []      # timed words (see _timed_words) for audio that left the buffer
        self.pending: list[list] = []        # timed words of the last decode
        self.last = Update(0.0, "", lang=b.lang if b.lang != "auto" else "")

    def feed(self, chunk) -> list[Update]:
        chunk = np.asarray(chunk, dtype=np.float32).reshape(-1)
        updates: list[Update] = []
        offset = 0
        while offset < len(chunk):
            piece_size = min(len(chunk) - offset, self.b.max_samples)
            overflow = max(0, len(self.audio) + piece_size - self.b.max_samples)
            should_decode_before_trim = (
                overflow > 0 and self.start + overflow > self.decoded_at
            )
            if should_decode_before_trim:
                updates.append(self._decode())

            if overflow > 0:
                self._commit(overflow)
                self.audio = self.audio[overflow:]
                self.start += overflow

            self.audio = np.concatenate([self.audio, chunk[offset:offset + piece_size]])
            self.total += piece_size
            offset += piece_size

            if self.total - self.decoded_at >= self.b.hop and len(self.audio) >= SR // 4:
                updates.append(self._decode())

        return updates

    def finish(self) -> Update:
        if self.total > self.decoded_at and self.total >= SR // 10:
            self._decode()
        return self.last

    def _commit(self, cut: int) -> None:
        """Move the words decoded for the audio about to leave the buffer into the prefix."""
        boundary = self.start + cut
        keep = []
        for word in self.pending:
            if word[3] <= boundary:
                self.committed.append(word)
            else:
                keep.append(word)
        self.pending = keep

    def _decode(self) -> Update:
        t0 = time.perf_counter()
        r = self._decode_audio()
        self.decoded_at = self.total
        self.pending = [p for p in self._timed_words(r) if p[0]]
        timed = self.committed + self.pending
        words = [[w[0], w[1]] for w in timed]
        word_times = [(round(w[2] / SR, 3), round(w[3] / SR, 3)) for w in timed]
        text = r.text.strip()
        if self.committed:
            prefix = " ".join(w[0] for w in self.committed)
            text = f"{prefix} {text}".strip()
        lang = self.b.lang if self.b.lang != "auto" else langid.detect(text, self.b.languages, default=self.last.lang)
        self.seq += 1
        self.last = Update(round(self.total / SR, 3), text, words, [], lang,
                           round((time.perf_counter() - t0) * 1e3, 1), seq=self.seq, word_times=word_times,
                           word_times_exact=bool(timed) and all(w[4] for w in timed))
        return self.last

    def _timed_words(self, decoded) -> list[list]:
        """[word, confidence, start sample, end sample, timed] for each word of one decode, the samples
        counted from the start of the stream. Parakeet TDT aligns every token to the encoder frames
        it was emitted on (parakeet_mlx AlignedToken: start, duration, end), so a word starts where
        its first token starts and ends where its last one ends. A token with no start of its own
        (a model that only reports where words end) starts where the word before it ended, and the
        word is marked as not timed."""
        words: list = []
        for token in (token for sentence in decoded.sentences for token in sentence.tokens):
            raw = getattr(token, "confidence", None)   # a real 0.0 is certain, not missing
            confidence = 1.0 if raw is None else float(raw)
            start = getattr(token, "start", None)
            end_sample = self._sample(getattr(token, "end", None))
            if token.text.startswith(" ") or not words:
                previous_end = words[-1][3] if words else self.start
                start_sample = previous_end if start is None else self._sample(start)
                words.append([token.text.strip(), confidence, start_sample, end_sample, start is not None])
                continue

            words[-1][0] += token.text
            words[-1][1] *= confidence
            words[-1][3] = end_sample
            words[-1][4] = words[-1][4] and start is not None

        return words

    def _sample(self, seconds: float | None) -> int:
        """The absolute sample of a time the decoder gives in seconds of the current buffer."""
        return int(round(self.start + (0.0 if seconds is None else seconds) * SR))

    def _decode_audio(self):
        return self.b.decode(self.audio)


class _ScreenStream(_Stream):
    def __init__(self, b: ParakeetRedecode):
        super().__init__(b)
        self.screen: HotList | None = None

    def prefer(self, words: list[str]) -> None:
        """Favour these words (the labels of the window in front) for the rest of this utterance."""
        self.screen = self.b.prepare_screen_words(words)

    def _decode_audio(self):
        return self.b.decode(self.audio, self.screen)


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
