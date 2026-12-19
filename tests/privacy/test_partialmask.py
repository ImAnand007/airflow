"""Partial transcripts hide spoken secrets and fail closed, with fakes only."""
import pytest

from runtime.service import HIDDEN_TEXT, Service


class QuietService(Service):
    """A service whose secure input probe is off, so tests never touch the Mac."""

    @staticmethod
    def _secure() -> bool:
        return False


class FakeOverlay:
    def __init__(self) -> None:
        self.transcripts: list[tuple[str, str]] = []

    def transcript(self, text: str, lang: str = "") -> None:
        self.transcripts.append((text, lang))


def _emit_partial(text: object, lang: str) -> tuple[list[dict], FakeOverlay]:
    events: list[dict] = []
    service = QuietService(overlay=False, on_event=lambda kind, data: events.append({"kind": kind, **data}))
    overlay = FakeOverlay()
    service.overlay = overlay

    service._emit("transcript", {"text": text, "lang": lang})

    return events, overlay


@pytest.mark.parametrize(("lang", "spoken", "expected"), [
    ("en", "the password is hunter2", "the password is " + HIDDEN_TEXT),
    ("es", "la contraseña es hunter2", "la contraseña es " + HIDDEN_TEXT),
])
def test_a_spoken_password_is_hidden_while_speaking(lang: str, spoken: str, expected: str) -> None:
    events, overlay = _emit_partial(spoken, lang)

    assert events == [{"kind": "transcript", "text": expected, "lang": lang}]
    assert overlay.transcripts == [(expected, lang)]


@pytest.mark.parametrize(("lang", "private_text"), [
    ("en", ["the password is hunter2"]),
    ("es", ["la contraseña es hunter2"]),
])
def test_a_transcript_whose_masking_fails_is_hidden_and_keeps_its_language(
        lang: str, private_text: list[str], caplog: pytest.LogCaptureFixture) -> None:
    events, overlay = _emit_partial(private_text, lang)

    assert events == [{"kind": "transcript", "text": HIDDEN_TEXT, "lang": lang}]
    assert overlay.transcripts == [(HIDDEN_TEXT, lang)]
    assert "hunter2" not in repr(events) + repr(overlay.transcripts) + caplog.text


def test_a_transcript_in_a_language_without_a_pack_stays_hidden() -> None:
    events, overlay = _emit_partial("the password is hunter2", "zz")

    assert events == [{"kind": "transcript", "text": HIDDEN_TEXT, "lang": "zz"}]
    assert overlay.transcripts == [(HIDDEN_TEXT, "zz")]
