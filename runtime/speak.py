from __future__ import annotations

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass

from .realtime.schema import Speaker

DEFAULT_MAX_CHARACTERS = 220
DEFAULT_RATE = 0.5
DEFAULT_SPEAKS_WHILE_CAPTURING = False

_FENCED_CODE = re.compile(r"```.*?```", re.DOTALL)
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_HTML_TAG = re.compile(r"<[^>\n]{1,80}>")
_HEADING = re.compile(r"(?m)^\s{0,3}#{1,6}\s*")
_LIST_BULLET = re.compile(r"(?m)^\s{0,3}(?:[-*+]|\d{1,3}[.)])\s+")
_QUOTE = re.compile(r"(?m)^\s{0,3}>\s?")
_BOLD = re.compile(r"\*\*|__")
_ITALIC = re.compile(r"(?<![\w*])\*(?=\S)|(?<=\S)\*(?![\w*])|(?<![\w_])_(?=\S)|(?<=\S)_(?![\w_])")
_WHITESPACE = re.compile(r"\s+")
_URL_ONLY = re.compile(r"^(?:<?https?://|www\.)\S*$")
_HAS_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


@dataclass(frozen=True)
class Speech:
    enabled: bool = True
    max_characters: int = DEFAULT_MAX_CHARACTERS
    rate: float = DEFAULT_RATE
    speaks_while_capturing: bool = DEFAULT_SPEAKS_WHILE_CAPTURING


@dataclass(frozen=True)
class SpeechChoice:
    is_enabled: Callable[[], bool]
    settings_revision: Callable[[], object] | None = None


def settings() -> Speech:
    """The speech output settings from data/fast.yaml `speech`; the person's saved choice is read per reply."""
    from .fast import config
    block = config().get("speech") or {}
    return Speech(
        enabled=bool(block.get("enabled", True)),
        max_characters=int(block.get("max_chars", DEFAULT_MAX_CHARACTERS)),
        rate=float(block.get("rate", DEFAULT_RATE)),
        speaks_while_capturing=bool(block.get("while_capturing", DEFAULT_SPEAKS_WHILE_CAPTURING)),
    )


def strip_markup(text: str) -> str:
    """The plain text of a reply: code fences, links and markup removed."""
    plain = _FENCED_CODE.sub(" ", text)
    plain = _IMAGE.sub(" ", plain)
    plain = _LINK.sub(r"\1", plain)
    plain = _HTML_TAG.sub(" ", plain)
    plain = _HEADING.sub("", plain)
    plain = _LIST_BULLET.sub("", plain)
    plain = _QUOTE.sub("", plain)
    plain = _BOLD.sub("", plain)
    plain = _ITALIC.sub("", plain)
    return _WHITESPACE.sub(" ", plain).strip()


def is_unspoken(text: str) -> bool:
    """Whether this text is nothing to say out loud: empty, only a URL, or only numbers."""
    if not text:
        return True
    if _URL_ONLY.match(text):
        return True
    return _HAS_LETTER.search(text) is None


def limit_characters(text: str, maximum: int) -> str:
    """The first `maximum` characters of `text`, cut at a word boundary; empty when `maximum` is not positive."""
    if maximum <= 0:
        return ""
    if len(text) <= maximum:
        return text

    clipped = text[:maximum]
    if text[maximum].isspace():
        return clipped.rstrip()

    boundary = clipped.rfind(" ")
    return (clipped[:boundary] if boundary > 0 else clipped).rstrip()


class Announcer:
    def __init__(self, speaker: Speaker, settings: Speech, choice: SpeechChoice) -> None:
        self._speaker = speaker
        self._settings = settings
        self._choice = choice
        self._guard = threading.Lock()
        self._is_capturing = False
        self._is_audible = False
        self._revision_at_answer: object | None = None

    def set_capturing(self, is_capturing: bool) -> None:
        """Record whether the microphone is capturing a command right now."""
        with self._guard:
            self._is_capturing = is_capturing

    def is_speaking_wanted(self) -> bool:
        """Whether replies may be spoken now: data/fast.yaml allows it and the person's saved choice is on."""
        return self._settings.enabled and self._choice.is_enabled()

    def answer(self, text: str, language: str) -> bool:
        """Speak a short reply when the policy allows it; True when something was spoken.

        The person's saved choice is read here, so turning it off silences the next reply and
        turning it on speaks the next one without a restart. Nothing is spoken while the
        microphone captures a command unless the settings allow it, and only text worth saying
        after markup is stripped and cut to `max_characters`.
        """
        with self._guard:
            if not self.is_speaking_wanted():
                self._hush_locked()
                return False

            spoken = self._prepare(text)
            if not spoken:
                return False

            self._speaker.say(spoken, language)
            self._is_audible = True
            self._revision_at_answer = self._revision()
            return True

    def hush(self) -> None:
        """Stop speaking at once, dropping whatever was queued."""
        with self._guard:
            self._hush_locked()

    def hush_if_disabled(self) -> None:
        """Stop a reply in progress when speaking is off, or the saved settings were written after it started.

        The choice and the stop are one critical section, so a watcher that read a stale choice
        can never stop a newer reply, and a mute that starts and ends between two watcher ticks
        is still seen because the settings revision changed.
        """
        with self._guard:
            if self._is_audible and self._is_outdated():
                self._hush_locked()

    def _is_outdated(self) -> bool:
        if not self.is_speaking_wanted():
            return True

        revision = self._choice.settings_revision
        return revision is not None and revision() != self._revision_at_answer

    def _revision(self) -> object | None:
        revision = self._choice.settings_revision
        return revision() if revision is not None else None

    def _hush_locked(self) -> None:
        self._is_audible = False
        self._speaker.stop()

    def _prepare(self, text: str) -> str:
        if self._is_capturing and not self._settings.speaks_while_capturing:
            return ""

        plain = strip_markup(text)
        if is_unspoken(plain):
            return ""
        return limit_characters(plain, self._settings.max_characters)
