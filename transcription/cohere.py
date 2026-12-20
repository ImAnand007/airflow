from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from .base import SR, Backend, Update
from .parakeet import _Stream as ParakeetStream

WORD_MARKER = "\u2581"


@dataclass(frozen=True)
class Token:
    text: str
    end: float
    confidence: float


@dataclass(frozen=True)
class Sentence:
    tokens: list[Token]


@dataclass(frozen=True)
class Transcript:
    text: str
    sentences: list[Sentence]


class CohereRedecode(Backend):
    name = "cohere_redecode"

    def __init__(self, model: str, hop_ms: int = 160, max_seconds: float = 20.0, lang: str = "auto",
                 languages: list[str] | None = None, device: str | None = None,
                 mlx_available: bool | None = None) -> None:
        """Load the model and pay its first decode here, not inside the first utterance.

        Args:
            model: Hugging Face id of the model, already present in the local cache.
            hop_ms: how often the audio heard so far is decoded again.
            max_seconds: how much audio the rolling buffer keeps.
            lang: a language code to force, or "auto" to let the model detect it.
            languages: the language packs installed, used to pick the language when there is one.
            device: "mlx" to decode through mlx-audio, "mps" or "cpu" through torch; None returns
                MLX when mlx-audio is installed, else the GPU when there is one.
            mlx_available: whether mlx-audio can be imported, for tests; None checks. Read only
                when device is None.
        """
        self.model_id = model
        self.hop = int(SR * hop_ms / 1000)
        self.max_samples = int(SR * max_seconds)
        self.lang, self.languages = lang, languages
        self.device = _choose_device(device, mlx_available)
        self.model, self.processor = self._load(self.model_id, self.device)
        self.decode(np.zeros(SR // 2, dtype=np.float32))

    def _load(self, model_id: str, device: str) -> tuple:
        """Load the weights for `device`: mlx-audio on MLX, transformers and torch otherwise."""
        if device == "mlx":
            from runtime import mem
            mem.tune_mlx()
            from mlx_audio.stt import load
            return load(model_id, lazy=False), None

        import torch
        from transformers import AutoModelForSpeechSeq2Seq, AutoProcessor

        processor = AutoProcessor.from_pretrained(model_id)
        dtype = torch.float16 if device == "mps" else torch.float32
        model = AutoModelForSpeechSeq2Seq.from_pretrained(model_id, dtype=dtype).to(device).eval()
        return model, processor

    def request_language(self) -> str | None:
        """The language to force, or None to let the model detect one."""
        if self.lang != "auto":
            return self.lang

        if self.languages and len(self.languages) == 1:
            return self.languages[0]

        return None

    def transcribe(self, audio: np.ndarray, language: str | None) -> Transcript:
        """Decode the audio so far, with a confidence per word."""
        if self.device == "mlx":
            return self._transcribe_mlx(audio, language)
        return self._transcribe_torch(audio, language)

    def _transcribe_torch(self, audio: np.ndarray, language: str | None) -> Transcript:
        import torch

        inputs = self.processor.apply_transcription_request(audio, language=language).to(
            self.model.device, dtype=self.model.dtype)
        with torch.inference_mode():
            generated = self.model.generate(**inputs, output_scores=True, return_dict_in_generate=True)

        text = self.processor.decode(generated.sequences, skip_special_tokens=True,
                                     audio_chunk_index=inputs["audio_chunk_index"])[0]
        tokens = generated.sequences[0, inputs["decoder_input_ids"].shape[1]:].tolist()
        confidences = _token_confidences(generated.scores, tokens)
        words = _words(self.processor.tokenizer, tokens, confidences)
        return Transcript(text, [Sentence(_with_end_times(words, len(audio) / SR))])

    def _transcribe_mlx(self, audio: np.ndarray, language: str | None) -> Transcript:
        token_ids, confidences = self._mlx_tokens(audio, language)
        tokenizer = self.model._tokenizer
        text = tokenizer.decode(token_ids, skip_special_tokens=True).strip()
        words = _words(_MlxTokenizer(tokenizer), token_ids, confidences)
        return Transcript(text, [Sentence(_with_end_times(words, len(audio) / SR))])

    def _mlx_tokens(self, audio: np.ndarray, language: str | None, max_tokens: int = 1024) -> tuple:
        """Greedily decode on MLX and keep the probability of each token it chose.

        `mlx-audio`'s generate returns text only, so this repeats its own greedy loop on the
        same pieces it calls: the frontend, `encode`, `make_cache`, `prompt_tokens`, `decode`
        and the decoder's projection, all of `mlx_audio.stt.models.cohere_asr_v2`.
        """
        import mlx.core as mx

        waveform = mx.array(audio, dtype=mx.float32)
        waveform = self.model._frontend._normalize_waveform(waveform)
        if waveform.size == 0:
            return [], []

        features, lengths = self.model._frontend([waveform])
        weights_dtype = self.model.model["encoder"].subsampler.layers[0].weight.dtype
        encoded, valid, _ = self.model.encode(features.astype(weights_dtype), lengths)
        memory = self.model.model["decoder"].proj(encoded)
        prompt = self.model.prompt_tokens(language or "auto", "verbatim")
        limit = self.model.config.decoder_config.get("max_position_embeddings", 4096)
        budget = min(max_tokens, limit - len(prompt))
        cache, ids = self.model.make_cache(), mx.array([prompt])
        token_ids, confidences = [], []
        for _ in range(budget):
            logits = self.model.decode(ids, memory, valid, cache)
            last = logits[:, -1]
            chosen = mx.argmax(last, axis=-1)
            token = int(chosen.item())
            if token == self.model.config.eos_token_id:
                break

            probability = mx.softmax(last.astype(mx.float32), axis=-1)[0, token]
            token_ids.append(token)
            confidences.append(float(probability.item()))
            ids = chosen[:, None]

        return token_ids, confidences

    def decode(self, audio: np.ndarray) -> Transcript:
        """Decode the audio so far in the configured language."""
        return self.transcribe(audio, self.request_language())

    def stream(self) -> _AgreedStream:
        return _AgreedStream(self)


class _AgreedStream(ParakeetStream):
    """A re-decode stream that shows a word only once two decodes in a row agree on it.

    A short clip makes this model invent words; a guess the next decode drops would otherwise
    reach the product as a command. The final update is never held back: it is what was heard.
    """

    def __init__(self, backend: CohereRedecode) -> None:
        super().__init__(backend)
        self.previous: list = []
        self.decoded: Update | None = None

    def _decode(self) -> Update:
        full = super()._decode()
        agreed = _agreed_count(self.previous, full.words)
        self.previous = list(full.words)
        self.decoded = full

        held = full.words[:agreed]
        self.last = replace(full, text=" ".join(word for word, _ in held), words=held,
                            word_times=full.word_times[:agreed])
        return self.last

    def finish(self) -> Update:
        if self.total >= SR // 10 and (self.decoded is None or self.total > self.decoded_at):
            self.decoded = super()._decode()
            self.previous = list(self.decoded.words)

        return self.decoded if self.decoded is not None else self.last


def _agreed_count(previous: list, current: list) -> int:
    """How many words of `current` the previous decode already had, in the same order."""
    agreed = 0
    for before, after in zip(previous, current):
        if before[0] != after[0]:
            break
        agreed += 1

    return agreed


def _token_confidences(scores: tuple, token_ids: list[int]) -> list[float]:
    """The probability the model gave each token it chose."""
    return [float(logits.softmax(-1)[0, int(token)]) for logits, token in zip(scores, token_ids)]


def _words(tokenizer, token_ids: list[int], confidences: list[float]) -> list[Token]:
    """Group the tokens of one decode into words, each with the product of its token probabilities.

    A word keeps the leading space its first token carries: the stream groups tokens again and
    starts a word where that space is.
    """
    words: list[Token] = []
    for token_id, confidence in zip(token_ids, confidences):
        piece = tokenizer.convert_ids_to_tokens(int(token_id))
        if piece is None or piece.startswith("<|"):
            continue

        text = piece.replace(WORD_MARKER, " ")
        if text.startswith(" ") or not words:
            words.append(Token(text, 0.0, confidence))
            continue

        last = words[-1]
        words[-1] = Token(last.text + text, 0.0, last.confidence * confidence)

    return [word for word in words if word.text.strip()]


class _MlxTokenizer:
    def __init__(self, tokenizer) -> None:
        self.tokenizer = tokenizer

    def convert_ids_to_tokens(self, token_id: int) -> str | None:
        return self.tokenizer.id_to_token(int(token_id))


def _with_end_times(words: list[Token], duration: float) -> list[Token]:
    """Spread each word's end over the audio by its length: this model reports no timings."""
    spoken = sum(len(word.text.strip()) for word in words)
    if not spoken:
        return words

    passed = 0
    timed = []
    for word in words:
        passed += len(word.text.strip())
        timed.append(Token(word.text, duration * passed / spoken, word.confidence))

    return timed


def _choose_device(device: str | None, mlx_available: bool | None,
                   mps_available: bool | None = None) -> str:
    """Where to decode: the caller's choice, MLX when mlx-audio is installed, else torch."""
    if device is not None:
        return device

    if mlx_available is None:
        mlx_available = _has_mlx_audio()
    if mlx_available:
        return "mlx"

    if mps_available is None:
        mps_available = _has_mps()

    return "mps" if mps_available else "cpu"


def _has_mlx_audio() -> bool:
    import importlib.util

    return importlib.util.find_spec("mlx_audio") is not None


def _has_mps() -> bool:
    import torch

    return torch.backends.mps.is_available()


def whole_sentence(model: str, make=None):
    """listen(chunks, lang) -> text: the whole sentence heard once in the given language, by one
    model loaded the first time it is needed and shared afterwards.

    Args:
        model: the model's name.
        make: builds the backend from the model's name; the real one when not given.
    """
    import threading
    box: dict = {}
    lock = threading.Lock()

    def listen(chunks: list, lang: str) -> str:
        audio = np.concatenate([np.asarray(chunk, dtype=np.float32).reshape(-1) for chunk in chunks]) if chunks else np.zeros(0, dtype=np.float32)
        if audio.size < SR // 10:
            return ""
        with lock:
            if "backend" not in box:
                from .local import cached_model

                box["backend"] = make(model) if make else CohereRedecode(cached_model(model), lang=lang)
            return box["backend"].transcribe(audio, lang).text.strip()

    return listen
