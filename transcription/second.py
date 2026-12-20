"""A second hearing for a sentence the first one did not make sense of.

The multilingual model decides the language of every sentence by itself, and on a short
command with a foreign name it often decides wrong: "andá a GitHub" came out in Cyrillic and
"abrime YouTube" as an English question (the owner's recordings). When the rules find no verb
they know in what was heard, the same audio is given to the small model of one language at a
time, the user's own first, and its transcript is used if the rules do recognise a command in
it. Sentences that were understood the first time never pay for this.

    second = SecondOpinion(understood)              # understood(text, lang) -> bool
    better = second.better(chunks, text, lang)      # (text, lang) or None

Measured on the owner's 51 recordings: see documentation/DECISIONS.md. The per-language models
and Whisper are torch; a runtime without it hears the sentence again with one model on MLX
(`from_config`).
"""
from __future__ import annotations

import sys
from functools import partial

from runtime import capacity
from runtime import lang as L

from .base import Backend
from .local import cached_model

DEFAULT_WHOLE = "CohereLabs/cohere-transcribe-2.0-nano"
_PER_LANGUAGE_NAME = "the per-language model"
_WHOLE_SENTENCE_NAME = "the whole-sentence model"
_LAST_RESORT_NAME = "the last resort"
_REPORTED: set = set()


def _report_once(name: str, message: str) -> None:
    """Say it once, on the error stream: a configured hearing that cannot load must not fall back
    in silence (the log names the model and the error type)."""
    if name in _REPORTED:
        return
    _REPORTED.add(name)
    print(f"second hearing: {message}", file=sys.stderr)


def _report_cannot_hear(name: str, error: BaseException) -> None:
    """Report a hearing failure by model name and error type, without exception text."""
    _report_once(name, f"{name} cannot hear ({type(error).__name__})")


def _torch_installed() -> bool:
    import importlib.util
    return importlib.util.find_spec("torch") is not None


class SecondOpinion:
    def __init__(self, understood, languages: list[str] | None = None, load=None, last=None, whole=None):
        """last: last(chunks, lang) -> text, a slower and stronger model asked when the small
        ones did not help either (transcription/whisper.py); None for no third hearing.
        whole: whole(chunks, lang) -> text, one model that hears the whole sentence in a given
        language; when given it is the only second hearing (no per-language models, no last)."""
        self.understood = understood
        self.languages = languages
        self._load = load or self._per_language
        self._last = last
        self._whole = whole
        self._backends: dict = {}

    @staticmethod
    def _per_language(code: str) -> Backend:
        from . import config

        speech = L.load(code).stt
        model = cached_model(speech["model"])
        threads = (config().get("per_language") or {}).get("threads", 1)

        from .moonshine import MoonshineStream

        return MoonshineStream(code, speech["engine"], model, guess=speech.get("guess", 0), threads=threads)

    def _order(self) -> list[str]:
        if self.languages is not None:
            return list(self.languages)
        from .langid import preferred
        codes = L.standalone()
        first = preferred(codes)
        return ([first] if first in codes else []) + [c for c in codes if c != first]

    def hear(self, code: str, chunks: list) -> str:
        if code not in self._backends:
            self._backends[code] = self._load(code)       # loaded the first time it is needed, then kept
        stream = self._backends[code].stream()
        for chunk in chunks:
            for _ in stream.feed(chunk):
                pass
        return stream.finish().text.strip()

    def better(self, chunks: list, text: str, lang: str) -> tuple[str, str] | None:
        """A transcript the rules understand, from a per-language model, or None: when the first
        one was understood, when there is no audio, or when no model does better."""
        if not chunks or self.understood(text, lang):
            return None
        if self._whole is not None:
            return self._ask(self._whole, chunks, _WHOLE_SENTENCE_NAME)
        for code in self._order():
            try:
                heard = self.hear(code, chunks)
            except Exception as error:  # noqa: BLE001  a model that fails is not a reason to lose the command
                _report_cannot_hear(_PER_LANGUAGE_NAME, error)
                continue
            if heard and self.understood(heard, code):
                return heard, code
        if self._last is not None:
            return self._ask(self._last, chunks, _LAST_RESORT_NAME)
        return None

    def _ask(self, listen, chunks: list, name: str) -> tuple[str, str] | None:
        """What `listen(chunks, code)` heard in the first language whose rules understand it. A
        model that cannot hear is reported once, by name and error type, and the next language is
        tried: nothing is lost, and nothing falls back in silence."""
        for code in self._order():
            try:
                heard = listen(chunks, code)
            except Exception as error:  # noqa: BLE001  a model that fails is not a reason to lose the command
                _report_cannot_hear(name, error)
                continue
            if heard and self.understood(heard, code):
                return heard, code
        return None


def from_config(understood, torch_installed: bool | None = None,
                policy: capacity.Settings | None = None,
                configuration: dict | None = None, *, language: str = "auto") -> SecondOpinion:
    """The second hearing data/stt.yaml names (`second_hearing.engine`): `cohere`, one model that
    hears the whole sentence again; or `per_language` (the default), the small model of each
    language and then the last resort. A runtime without torch cannot load the per-language
    models, so it hears the sentence again with the one model the settings name under
    `second_hearing.no_torch` instead. The memory policy limits which hearings run.

    Args:
        understood: understood(text, lang) -> bool, whether the rules recognise a command.
        torch_installed: whether this runtime has torch; None checks.
        policy: the memory settings, resolved on first use by default.
        configuration: the settings to read; None reads data/stt.yaml.
        language: the requested speech language or automatic detection.
    """
    from . import config

    policy = policy or capacity.settings()
    settings = config() if configuration is None else configuration
    chosen = settings.get("second_hearing") or {}
    if language != "auto" and language not in L.available():
        raise ValueError("Unknown speech language")

    selected = None if language == "auto" else [language]
    whole_languages = selected if policy.whole_sentence_models else []
    if chosen.get("engine") == "cohere":
        return _whole_sentence(understood, str(chosen["model"]), whole_languages)

    from . import whisper

    last = partial(whisper.transcribe, policy=policy)
    if selected and language not in L.standalone():
        return SecondOpinion(understood, whole_languages, whole=last)

    present = _torch_installed() if torch_installed is None else torch_installed
    if not present:
        fallback = chosen.get("no_torch") or {}
        return _whole_sentence(understood, str(fallback.get("model") or DEFAULT_WHOLE), whole_languages)

    languages = selected if policy.second_hearing else []
    return SecondOpinion(understood, languages, last=last)


def _whole_sentence(understood, model: str, languages: list[str] | None) -> SecondOpinion:
    from .cohere import whole_sentence

    return SecondOpinion(understood, languages, whole=whole_sentence(model))
