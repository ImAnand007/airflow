"""Small per-language streaming models on the CPU, through Earlybird's incremental engine
(vendor/earlybird, MIT): no hold-back, three padding frames after the audio.

  engine: earlybird          the released Earlybird-29M (English, 4-bit packed weights)
  engine: moonshine_stream   any Moonshine streaming checkpoint (e.g. moonshine-streaming-tiny-es),
                             run with the same engine: early words without any training
"""
from __future__ import annotations

import importlib
import time
from types import ModuleType
from typing import Protocol

from .base import Backend, Update

INSTALL_OPTIONAL_DEPENDENCIES = "uv sync --locked --group full"


class ModuleImporter(Protocol):
    def __call__(self, name: str) -> ModuleType: ...


def _missing_dependency_message(module_name: str) -> str:
    return (
        f"per-language speech models require the optional dependency {module_name!r}; "
        f"install them with: {INSTALL_OPTIONAL_DEPENDENCIES}"
    )


def _import_optional(module_name: str, importer: ModuleImporter) -> ModuleType:
    try:
        return importer(module_name)
    except ModuleNotFoundError as error:
        missing_name = error.name or module_name
        raise ImportError(_missing_dependency_message(missing_name)) from error


def _import_speech_dependencies(
    importer: ModuleImporter = importlib.import_module,
) -> tuple[ModuleType, ModuleType, ModuleType]:
    """Import torch, transformers and the vendored Earlybird engine only when a model loads."""
    torch_module = _import_optional("torch", importer)
    transformers_module = _import_optional("transformers", importer)
    earlybird_module = _import_optional("vendor.earlybird.earlybird", importer)
    return torch_module, transformers_module, earlybird_module


def _load_earlybird(model: str, threads: int, importer: ModuleImporter = importlib.import_module) -> object:
    _, _, earlybird_module = _import_speech_dependencies(importer)
    return earlybird_module.Earlybird.from_pretrained(model, threads=threads)


def _load_moonshine(model: str, threads: int, importer: ModuleImporter = importlib.import_module) -> object:
    torch_module, transformers_module, earlybird_module = _import_speech_dependencies(importer)
    torch_module.set_num_threads(threads)
    loaded_model = transformers_module.MoonshineStreamingForConditionalGeneration.from_pretrained(model).eval()
    tokenizer = transformers_module.AutoTokenizer.from_pretrained(model)
    return earlybird_module.Earlybird(loaded_model, tokenizer)


class MoonshineStream(Backend):
    name = "moonshine_stream"

    def __init__(self, lang: str, engine: str, model: str, guess: int = 0, threads: int = 1):
        self.lang, self.guess = lang, int(guess)
        if engine == "earlybird":
            self.eb = _load_earlybird(model, threads)
        elif engine == "moonshine_stream":
            self.eb = _load_moonshine(model, threads)
        else:
            raise ValueError(f"unknown per-language STT engine {engine!r}")
        self.languages = (lang,)

    def stream(self):
        return _Stream(self)


class _Stream:
    def __init__(self, b: MoonshineStream):
        self.b, self.s = b, b.eb.stream(guess=b.guess)

    def _wrap(self, u, ms: float) -> Update:
        return Update(u.time, u.text, list(u.words), list(u.guess), self.b.lang, round(ms, 1))

    def feed(self, chunk) -> list[Update]:
        t0 = time.perf_counter()
        us = self.s.feed(chunk)
        ms = (time.perf_counter() - t0) * 1e3 / max(1, len(us))
        return [self._wrap(u, ms) for u in us]

    def finish(self) -> Update:
        t0 = time.perf_counter()
        u = self.s.finish()
        return self._wrap(u, (time.perf_counter() - t0) * 1e3)


class PickByConfidence(Backend):
    """Several per-language models on the same audio; each update comes from the model whose
    words are, on average, the most confident so far. This is the language detector of the
    per-language path."""
    name = "per_language_auto"

    def __init__(self, backends: dict[str, MoonshineStream]):
        self.backends = backends
        self.languages = tuple(backends)

    def stream(self):
        return _PickStream({c: b.stream() for c, b in self.backends.items()})


class _PickStream:
    def __init__(self, streams: dict):
        self.streams = streams

    @staticmethod
    def _score(u: Update) -> float:
        return sum(c for _, c in u.words) / len(u.words) if u.words else 0.0

    def _pick(self, per_lang: dict) -> Update:
        best = max(per_lang.values(), key=self._score)
        best.compute_ms = round(sum(u.compute_ms for u in per_lang.values()), 1)
        return best

    def feed(self, chunk) -> list[Update]:
        outs = {c: s.feed(chunk) for c, s in self.streams.items()}
        n = min(len(v) for v in outs.values())
        return [self._pick({c: v[i] for c, v in outs.items()}) for i in range(n)]

    def finish(self) -> Update:
        return self._pick({c: s.finish() for c, s in self.streams.items()})
