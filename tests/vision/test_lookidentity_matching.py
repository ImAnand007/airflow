"""What still counts as the same window when the picture is taken and before it is sent."""
from dataclasses import replace

import pytest

from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import capture_context, still_matches, take_context

APP = {"bundle_id": "com.apple.Safari", "pid": 7}
FRAME = [0.0, 0.0, 40.0, 40.0]
DOCUMENT = Binding("window", (0,), "page", "https://example.org/")


def window(**fields: object) -> Snapshot:
    """A bound browser window with one named control."""
    control = Element(1, "AXButton", "button", "Draw", frame=FRAME)
    base = Snapshot(app=dict(APP), window="Board", binding=DOCUMENT, elements=[control])

    return replace(base, **fields)


def look_with(monkeypatch: pytest.MonkeyPatch, strict_mode: bool) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": strict_mode})


def test_a_non_strict_recheck_keeps_the_identity_when_only_content_changed(monkeypatch):
    look_with(monkeypatch, False)
    before = take_context(window())

    after = replace(window(), texts=["Password"])

    assert still_matches(after, before)


def test_a_strict_recheck_refuses_content_that_changed(monkeypatch):
    look_with(monkeypatch, True)
    before = capture_context(window())

    after = replace(window(), texts=["Password"])

    assert not still_matches(after, before)


@pytest.mark.parametrize("strict_mode", [False, True])
def test_a_changed_document_is_refused_in_both_modes(monkeypatch, strict_mode):
    look_with(monkeypatch, strict_mode)
    builder = capture_context if strict_mode else take_context
    before = builder(window())

    after = replace(window(), binding=Binding("window", (0,), "page", "https://other.example.org/"))

    assert not still_matches(after, before)


@pytest.mark.parametrize("strict_mode", [False, True])
def test_a_changed_window_is_refused_in_both_modes(monkeypatch, strict_mode):
    look_with(monkeypatch, strict_mode)
    builder = capture_context if strict_mode else take_context
    before = builder(window())

    after = replace(window(), binding=Binding("other"))

    assert not still_matches(after, before)


@pytest.mark.parametrize("strict_mode", [False, True])
def test_a_changed_process_is_refused_in_both_modes(monkeypatch, strict_mode):
    look_with(monkeypatch, strict_mode)
    builder = capture_context if strict_mode else take_context
    before = builder(window())

    after = replace(window(), app={"bundle_id": "com.apple.Safari", "pid": 8})

    assert not still_matches(after, before)
