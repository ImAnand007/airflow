from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from runtime import preferences, target
from runtime.axtree import Element, Snapshot
from runtime.fast import config
from runtime.frames.gate import ChangeGate
from runtime.frames.policy import policy_for
from runtime.picturebudget import PictureContext
from runtime.picturescreen import Captured, PictureScreen
from runtime.realtime.pictures import ScreenPictures, pictures_allowed
from tests.support.vision_capture import BOARD, WINDOW_NUMBER, PictureReader, WindowPixels

APP = {"name": "Board", "bundle_id": "org.example.board", "pid": 7}
FRAME = [0.0, 0.0, 200.0, 120.0]
POLICY = replace(policy_for(None), change_threshold=100.0, heartbeat_in_seconds=3600.0)


@pytest.fixture(autouse=True)
def strict_looking(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    preferences.reset()
    target.clear()
    yield
    preferences.reset()
    target.clear()


def snapshot() -> Snapshot:
    control = Element(1, "AXButton", "button", "Draw", frame=[10.0, 10.0, 30.0, 30.0], handle="button")
    return Snapshot(app=dict(APP), window="Board", binding=BOARD, elements=[control])


class HookedPixels(WindowPixels):
    def __init__(self, image: object, words: str = "Draw") -> None:
        super().__init__(APP["pid"], image, FRAME.copy())
        self.number = WINDOW_NUMBER
        self.words = words
        self.on_read: Callable[[], None] | None = None

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        return (self.number, self.frame.copy()) if pid == self.pid else None

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        assert image is self.image
        self.reads += 1
        self.levels.append(level)
        if self.on_read is not None:
            hook, self.on_read = self.on_read, None
            hook()
        return [(self.words, [0.1, 0.1, 0.2, 0.1])] if self.words else []

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object:
        return image


class Session:
    def __init__(self, image: Image.Image, words: str = "Draw") -> None:
        self.snapshot = snapshot()
        self.reader = PictureReader(self.snapshot)
        self.pixels = HookedPixels(image, words)
        self.allowed = True
        self.captures: list[tuple[PictureContext, Captured]] = []
        screen = PictureScreen(self.reader, lambda: self.allowed, lambda: self.pixels)
        self.pictures = ScreenPictures(
            read_screen=lambda: self.snapshot,
            screen=screen,
            policy=POLICY,
            gate=ChangeGate(POLICY),
            allowed=lambda: self.allowed,
            clock=lambda: 0.0,
            on_capture=lambda context, captured: self.captures.append((context, captured)),
        )

    def revoke(self) -> None:
        self.allowed = False


def blank_window() -> Image.Image:
    return Image.new("RGB", (200, 120), "white")


def lightly_changed_window() -> Image.Image:
    image = blank_window()
    ImageDraw.Draw(image).rectangle((10, 10, 40, 40), fill=(245, 245, 245))
    return image


def changed_window() -> Image.Image:
    image = blank_window()
    ImageDraw.Draw(image).rectangle((10, 10, 40, 40), fill="black")
    return image


def test_every_turn_consent_follows_picturebudget_and_looking_off_wins(
        monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)
    monkeypatch.delenv("CHE_LOOK", raising=False)
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    path = str(tmp_path / "settings.json")
    preferences.save(preferences.Preferences(look=True, look_always=True), path)
    assert pictures_allowed() is True

    preferences.save(preferences.Preferences(look=False, look_always=True), path)
    assert pictures_allowed() is False

    monkeypatch.setenv("FREEFALL_LOOK", "0")
    preferences.save(preferences.Preferences(look=True, look_always=True), path)
    assert pictures_allowed() is False


def test_a_change_below_the_threshold_is_skipped_and_a_larger_change_is_sent() -> None:
    session = Session(blank_window())
    first = session.pictures()

    session.pixels.image = lightly_changed_window()
    between = session.pictures()

    session.pixels.image = changed_window()
    after = session.pictures()

    assert first is not None
    assert between is None
    assert after is not None


def test_consent_revoked_before_send_blocks_and_does_not_consume_the_gate() -> None:
    session = Session(blank_window())
    session.pixels.on_read = session.revoke

    assert session.pictures() is None

    session.allowed = True
    assert session.pictures() is not None


@pytest.mark.parametrize("lost", ["number", "frame"])
def test_identity_lost_before_send_blocks_and_does_not_consume_the_gate(lost: str) -> None:
    session = Session(blank_window())
    original_frame = session.pixels.frame.copy()

    def lose() -> None:
        if lost == "number":
            session.pixels.number = WINDOW_NUMBER + 1
        else:
            session.pixels.frame[0] = 5.0

    session.pixels.on_read = lose
    assert session.pictures() is None

    session.pixels.number = WINDOW_NUMBER
    session.pixels.frame = original_frame
    assert session.pictures() is not None


@pytest.mark.parametrize("words", ["", "Contraseña"])
def test_strict_ocr_refuses_a_capture_and_the_next_safe_capture_is_sent(words: str) -> None:
    session = Session(blank_window(), words=words)
    assert session.pictures() is None
    assert session.pixels.grabs == 1

    session.pixels.words = "Draw"
    assert session.pictures() is not None


def test_strict_send_rechecks_a_fresh_read_after_encoding() -> None:
    session = Session(blank_window())
    extra = Element(2, "AXButton", "button", "New", handle="extra")
    session.pixels.on_read = lambda: session.snapshot.elements.append(extra)

    assert session.pictures() is None

    session.snapshot.elements.remove(extra)
    assert session.pictures() is not None


def test_on_capture_sees_a_verified_capture_even_when_the_window_is_unchanged() -> None:
    session = Session(blank_window())

    assert session.pictures() is not None
    assert session.pictures() is None

    assert len(session.captures) == 2
    _, captured = session.captures[1]
    assert captured.number == WINDOW_NUMBER
    assert captured.frame == FRAME


def test_on_capture_runs_only_after_a_safe_capture() -> None:
    session = Session(blank_window(), words="Contraseña")
    assert session.pictures() is None
    assert session.captures == []

    session.pixels.words = "Draw"
    assert session.pictures() is not None
    assert len(session.captures) == 1
