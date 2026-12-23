"""Speech-to-text backends. `load("auto")` gives the default multilingual model;
`load("es", backend="per_language")` the small model declared in that language's pack."""
from __future__ import annotations

import os

import yaml

from runtime import lang as L

from .base import CHUNK, SR, Backend, Update  # noqa: F401

_CFG = os.path.join(L.ROOT, "data", "stt.yaml")


def config() -> dict:
    with open(_CFG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load(lang: str = "auto", backend: str | None = None) -> Backend:
    """lang: a language code, or "auto" to detect it among the installed packs."""
    cfg = config()
    backend = backend or cfg.get("default", "multilingual")
    codes = L.available() if lang == "auto" else [lang]
    for c in codes:
        L.load(c)                                   # fails early on an unknown code
    if backend == "multilingual":
        return build_multilingual(cfg["multilingual"], lang, codes)
    if backend == "per_language":
        codes = [code for code in codes if L.load(code).stt]
        if not codes:
            raise ValueError(f"no standalone speech model for {lang!r}, use multilingual")

        from .moonshine import MoonshineStream, PickByConfidence
        threads = (cfg.get("per_language") or {}).get("threads", 1)
        made = {c: MoonshineStream(c, L.load(c).stt["engine"], L.load(c).stt["model"],
                                   guess=L.load(c).stt.get("guess", 0), threads=threads) for c in codes}
        return made[codes[0]] if len(made) == 1 else PickByConfidence(made)
    raise ValueError(f"unknown STT backend {backend!r}")


def is_installed(backend: str | None = None) -> bool:
    """Whether the default speech model is on this Mac; another one is not looked for and counts as installed."""
    settings = config()
    section = settings["multilingual"]
    if (backend or settings.get("default")) != "multilingual" or section.get("engine") != "parakeet_redecode":
        return True

    from .local import resolve_model_source
    from .parakeet import packed_folder

    return packed_folder(int(section.get("bits", 0))) is not None or os.path.isdir(
        resolve_model_source(section["model"]))


def is_download_needed(backend: str | None = None) -> bool:
    """Whether loading the speech model would fetch it from the network first."""
    from .local import is_hugging_face_offline

    return not is_hugging_face_offline(os.environ) and not is_installed(backend)


def build_multilingual(section: dict, lang: str, codes: list[str], engines: dict | None = None) -> Backend:
    """Build the one-model backend that `section` (data/stt.yaml: multilingual) names.

    Args:
        section: the engine name, the model and its hop and buffer size.
        lang: a language code, or "auto" to detect it among the installed packs.
        codes: the language packs to detect among.
        engines: engine name to backend class; the real ones when not given.
    """
    engines = _engines() if engines is None else engines
    engine = section.get("engine")
    if engine not in engines:
        raise ValueError(f"unknown multilingual engine {engine!r}")

    return engines[engine](section["model"], hop_ms=section.get("hop_ms", 160),
                           max_seconds=section.get("max_seconds", 20), lang=lang, languages=codes)


def _engines() -> dict:
    """Every backend the multilingual section may name."""
    from .cohere import CohereRedecode
    from .parakeet import ParakeetRedecode

    return {"cohere_redecode": CohereRedecode, "parakeet_redecode": ParakeetRedecode}
