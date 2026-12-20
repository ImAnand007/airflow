from __future__ import annotations

import sys
from collections.abc import Callable
from functools import partial

from runtime import capacity
from runtime import lang as L

from .base import Backend
from .local import cached_model

Review = Callable[[str, str], str]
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
    def __init__(self, understood, languages: list[str] | None = None, load=None, last=None, whole=None,
                 identify: Callable[[list], tuple[str, str] | None] | None = None) -> None:
        """last: last(chunks, lang) -> text, a slower and stronger model asked when the small
        ones did not help either (transcription/whisper.py); None for no third hearing.
        whole: whole(chunks, lang) -> text, one model that hears the whole sentence in a given
        language; when given it is the only second hearing (no per-language models, no last)."""
        self.understood = understood
        self.languages = languages
        self._load = load or self._per_language
        self._identify = identify
        self._last = last
        self._whole = whole
        self._scorer = getattr(whole, "scores", None)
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

    def score_names(self, chunks: list, code: str, phrases: list[str]) -> list[float]:
        """Only compare local catalog names when the language and memory policy allow it."""
        if not self._scorer or not chunks or code not in L.available():
            return []
        if self.languages is not None and code not in self.languages:
            return []
        try:
            return self._scorer(chunks, code, phrases)
        except (RuntimeError, OSError, ValueError, ImportError, AttributeError, TypeError) as error:
            _report_cannot_hear(_WHOLE_SENTENCE_NAME, error)
            return []

    def compare(self, chunks: list, code: str) -> str:
        """Check only the original language, within the configured local model budget."""
        if not chunks or code not in self._order():
            return ""
        try:
            return self._whole(chunks, code) if self._whole else self.hear(code, chunks)
        except Exception as error:
            _report_cannot_hear(_WHOLE_SENTENCE_NAME if self._whole else _PER_LANGUAGE_NAME, error)
            return ""

    def better(self, chunks: list, text: str, lang: str, *, review: Review | None = None) -> tuple[str, str] | None:
        """A transcript the rules understand, from a per-language model, or None: when the first
        one was understood, when there is no audio, or when no model does better."""
        if not chunks or self.understood(text, lang):
            return None
        detect_first = self._identify is not None and lang not in self._order()
        if detect_first:
            detected = self._detected(self._identify, chunks)
            if detected:
                return detected
        if self._whole is not None:
            from .likelihood import share_encoding

            with share_encoding():
                answer = self._ask(self._whole, chunks, _WHOLE_SENTENCE_NAME, review)
            if answer or detect_first or self._identify is None:
                return answer
            return self._detected(self._identify, chunks)
        for code in self._order():
            try:
                heard = self.hear(code, chunks)
            except Exception as error:  # noqa: BLE001  a model that fails is not a reason to lose the command
                _report_cannot_hear(_PER_LANGUAGE_NAME, error)
                continue
            if heard and self.understood(heard, code):
                return heard, code
        if self._identify is not None and not detect_first:
            return self._detected(self._identify, chunks)
        if self._last is not None:
            return self._ask(self._last, chunks, _LAST_RESORT_NAME)
        return None

    def _detected(self, identify: Callable[[list], tuple[str, str] | None], chunks: list) -> tuple[str, str] | None:
        try:
            result = identify(chunks)
        except Exception as error:
            _report_cannot_hear(_LAST_RESORT_NAME, error)
            return None

        if not result:
            return None
        heard, code = result
        if heard and code in L.available() and self.understood(heard, code):
            return heard, code
        return None

    def _ask(self, listen, chunks: list, name: str, review: Review | None = None) -> tuple[str, str] | None:
        """What `listen(chunks, code)` heard in the first language whose rules understand it. A
        model that cannot hear is reported once, by name and error type, and the next language is
        tried: nothing is lost, and nothing falls back in silence."""
        for code in self._order():
            try:
                heard = listen(chunks, code)
            except Exception as error:  # noqa: BLE001  a model that fails is not a reason to lose the command
                _report_cannot_hear(name, error)
                continue
            if heard and review:
                heard = review(heard, code) or heard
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
        identify = partial(whisper.identify, policy=policy) if whole_languages is None else None
        model = str(fallback.get("model") or DEFAULT_WHOLE)
        return _whole_sentence(understood, model, whole_languages, identify)

    languages = selected if policy.second_hearing else []
    if languages is None and policy.whole_sentence_models:
        opinion = SecondOpinion(understood, identify=partial(whisper.identify, policy=policy))
    else:
        opinion = SecondOpinion(understood, languages, last=last)
    if policy.whole_sentence_models:
        from .cohere import whole_sentence

        fallback = chosen.get("no_torch") or {}
        opinion._scorer = whole_sentence(str(fallback.get("model") or DEFAULT_WHOLE)).scores
    return opinion


def _whole_sentence(understood, model: str, languages: list[str] | None,
                    identify: Callable | None = None) -> SecondOpinion:
    from .cohere import whole_sentence

    return SecondOpinion(understood, languages, whole=whole_sentence(model), identify=identify)
