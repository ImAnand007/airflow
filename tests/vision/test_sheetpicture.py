from __future__ import annotations

from dataclasses import replace

import pytest

from runtime import targetwindow
from runtime.binding import Binding
from runtime.picturebudget import take_context
from runtime.picturescreen import PictureScreen
from runtime.snapshot import Snapshot

APP = {"name": "Editor", "bundle_id": "org.example.editor", "pid": 7}
WINDOW = Snapshot(app=dict(APP), window="Clip", binding=Binding("window"))
SHEET = replace(WINDOW, scope="sheet", dialog="sheet")
BOUND_NUMBER, SHEET_NUMBER = 10, 11


class Pixels:
    def window_of(self, pid: int) -> tuple[int, list[float]]:
        return SHEET_NUMBER, [40.0, 40.0, 300.0, 200.0]


@pytest.fixture(params=[False, True])
def is_strict(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> bool:
    for place in ("runtime.picturebudget.strict", "runtime.picturescreen.strict"):
        monkeypatch.setattr(place, lambda: request.param)

    return request.param


def test_a_sheet_has_a_picture_of_its_own_unless_the_privacy_gates_are_on(is_strict: bool) -> None:
    context = take_context(SHEET)

    assert (context is None) is is_strict
    assert context != take_context(WINDOW)


def test_the_window_over_the_bound_one_is_pictured_only_when_it_is_its_sheet(
        is_strict: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(PictureScreen, "_answering", lambda *_: APP)
    monkeypatch.setattr(Binding, "matches", lambda *_: True)
    monkeypatch.setattr(targetwindow, "window_number", lambda *_: BOUND_NUMBER)
    screen = PictureScreen.__new__(PictureScreen)
    screen.reader = type("Reader", (), {"ax": None})()

    assert screen._selected(WINDOW, Pixels()) is None
    assert (screen._selected(SHEET, Pixels()) is None) is is_strict
