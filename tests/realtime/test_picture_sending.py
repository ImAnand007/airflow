from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from runtime import preferences
from runtime.frames.gate import ChangeGate
from runtime.realtime.pictures import ScreenPictures
from runtime.realtime.runner import SessionTap
from tests.support.realtime_sends import ControlledBackend, MutableClock, wait_until
from tests.realtime.test_build_pictures import (
    POLICY, FakeScreen, blank_window, changed_window, window,
)


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


class MutableScreen(FakeScreen):
    def __init__(self, image: object) -> None:
        super().__init__(image)
        self.is_current_now = True

    def is_current(self, context: object, selected: tuple[int, list[float]]) -> bool:
        """Report whether the selected window is still the one in front."""
        return self.is_current_now


class Wired:
    def __init__(self, clock: MutableClock | None = None) -> None:
        self.clock = clock if clock is not None else MutableClock()
        self.allowed = [True]
        self.screen = MutableScreen(blank_window())
        self.pictures = ScreenPictures(
            read_screen=window, screen=self.screen, policy=POLICY, gate=ChangeGate(POLICY),
            allowed=lambda: self.allowed[0], clock=self.clock,
        )
        self.backend = ControlledBackend()
        self.tap = SessionTap(self.backend, lambda kind, data: None, "en", clock=self.clock,
                              picture_permission=self.pictures.is_still_authorized)
        self.pictures = replace(self.pictures, on_authorize=self.tap.authorize_picture)
        self.tap.enable_outbox(capacity=16)

    def block(self) -> None:
        self.backend.blocked_sends += 1
        self.tap.send_audio(b"block")
        assert self.backend.entered.wait(1.0)

    def close(self) -> None:
        self.backend.release.set()
        self.tap.close()


def test_revoked_consent_after_queueing_skips_the_picture() -> None:
    wired = Wired()
    try:
        wired.block()
        jpeg = wired.pictures()
        assert jpeg is not None
        wired.tap.send_picture(jpeg)
        wired.allowed[0] = False
        wired.tap.send_text("marker")
        wired.backend.release.set()
        assert wait_until(lambda: "text" in wired.backend.log)
    finally:
        wired.close()

    assert wired.backend.pictures == []


def test_lost_window_selection_after_queueing_skips_the_picture() -> None:
    wired = Wired()
    try:
        wired.block()
        jpeg = wired.pictures()
        assert jpeg is not None
        wired.tap.send_picture(jpeg)
        wired.screen.is_current_now = False
        wired.tap.send_text("marker")
        wired.backend.release.set()
        assert wait_until(lambda: "text" in wired.backend.log)
    finally:
        wired.close()

    assert wired.backend.pictures == []


def test_strict_mode_turned_on_after_queueing_skips_the_picture(tmp_path: Path) -> None:
    preferences.save(preferences.Preferences(look_strict=False), str(tmp_path / "settings.json"))
    wired = Wired()
    try:
        wired.block()
        jpeg = wired.pictures()
        assert jpeg is not None
        wired.tap.send_picture(jpeg)
        preferences.save(preferences.Preferences(look_strict=True), str(tmp_path / "settings.json"))
        wired.tap.send_text("marker")
        wired.backend.release.set()
        assert wait_until(lambda: "text" in wired.backend.log)
    finally:
        wired.close()

    assert wired.backend.pictures == []


def test_a_newer_authorized_frame_makes_a_queued_picture_stale() -> None:
    wired = Wired()
    try:
        wired.block()
        first = wired.pictures()
        assert first is not None
        wired.tap.send_picture(first)
        wired.screen.image = changed_window()
        second = wired.pictures()
        assert second is not None and second != first
        wired.tap.send_text("marker")
        wired.backend.release.set()
        assert wait_until(lambda: "text" in wired.backend.log)
        assert wired.backend.pictures == []

        wired.tap.send_picture(second)
        wired.tap.send_text("again")
        assert wait_until(lambda: wired.backend.pictures == [second])
    finally:
        wired.close()


def test_picture_sending_enforces_the_minimum_gap_at_the_actual_send() -> None:
    clock = MutableClock()
    wired = Wired(clock=clock)
    try:
        first = wired.pictures()
        assert first is not None
        wired.tap.send_picture(first)
        wired.tap.send_text("one")
        assert wait_until(lambda: wired.backend.pictures == [first])
        assert wait_until(lambda: wired.backend.log.count("text") == 1)

        clock.advance(0.5)
        wired.screen.image = changed_window()
        second = wired.pictures()
        assert second is not None
        wired.tap.send_picture(second)
        wired.tap.send_text("two")
        assert wait_until(lambda: wired.backend.log.count("text") == 2)
        assert wired.backend.pictures == [first]

        clock.advance(0.5)
        wired.screen.image = other_window()
        third = wired.pictures()
        assert third is not None
        wired.tap.send_picture(third)
        wired.tap.send_text("three")
        assert wait_until(lambda: wired.backend.log.count("text") == 3)
        assert wired.backend.pictures == [first, third]
    finally:
        wired.close()


def test_only_the_latest_picture_queues_when_permission_is_not_wired() -> None:
    backend = ControlledBackend()
    tap = SessionTap(backend, lambda kind, data: None, "en", clock=time.monotonic)
    tap.enable_outbox(capacity=8)
    try:
        backend.blocked_sends += 1
        tap.send_audio(b"block")
        assert backend.entered.wait(1.0)
        tap.send_picture(b"first")
        tap.send_picture(b"second")
        backend.release.set()
        assert wait_until(lambda: backend.pictures == [b"second"])
    finally:
        backend.release.set()
        tap.close()


def other_window() -> Image.Image:
    image = blank_window()
    ImageDraw.Draw(image).rectangle((100, 10, 190, 90), fill="black")

    return image


def test_enabling_strict_after_pixel_check_does_not_authorize_the_capture(tmp_path: Path) -> None:
    path = str(tmp_path / "settings.json")
    preferences.save(preferences.Preferences(look_strict=False), path)
    wired = Wired()

    def change_policy(context: object, captured: object) -> None:
        preferences.save(preferences.Preferences(look_strict=True), path)

    try:
        pictures = replace(wired.pictures, on_capture=change_policy)
        assert pictures() is None
    finally:
        wired.close()
