from __future__ import annotations

from dataclasses import replace

from runtime import look, roundpicture
from runtime.picturebudget import PictureBudget
from tests.vision.test_look import named_window, session_on
from tests.vision.test_picturebudget import Screen, _snapshot


def test_a_picture_captured_ahead_is_used_when_the_read_still_matches() -> None:
    screen = Screen(*[_snapshot() for _ in range(3)])
    request = look.PictureRequest(screen, PictureBudget())
    ahead = roundpicture.start(request, _snapshot(), wanted=True)
    assert ahead is not None

    picture = roundpicture.take(ahead, request, _snapshot(), None)

    assert picture is not None and request.ok_to_send(_snapshot(), picture)


def test_a_picture_whose_identity_changed_is_dropped_and_taken_again() -> None:
    changed = replace(_snapshot(), binding=replace(_snapshot().binding, url="https://example.org/other"))
    screen = Screen(_snapshot(), _snapshot(), changed, changed, changed, changed)
    request = look.PictureRequest(screen, PictureBudget())
    ahead = roundpicture.start(request, _snapshot(), wanted=True)
    assert ahead is not None

    picture = roundpicture.take(ahead, request, changed, None)

    assert picture is not None and screen.grabs == 2
    assert request.ok_to_send(changed, picture)


def test_no_picture_is_started_when_the_round_wants_none() -> None:
    screen = Screen(*[_snapshot() for _ in range(2)])
    request = look.PictureRequest(screen, PictureBudget())

    assert roundpicture.start(request, _snapshot(), wanted=False) is None
    assert roundpicture.start(None, _snapshot(), wanted=True) is None
    assert roundpicture.take(None, request, _snapshot(), None) is not None
    assert screen.grabs == 1


def test_the_take_timings_are_reported_in_milliseconds() -> None:
    screen = Screen(*[_snapshot() for _ in range(2)])
    request = look.PictureRequest(screen, PictureBudget())
    request.take(_snapshot())

    timings = roundpicture.timing_ms(request)

    assert len(timings) == 1 and timings[0] >= 0.0


def test_the_session_report_carries_the_picture_timings(monkeypatch) -> None:
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    session, _ = session_on(monkeypatch, named_window, ["done"])

    report = session.handle("press the red icon", "en")

    assert report.pictures == 1 and len(report.picture_ms) == 1 and report.picture_ms[0] >= 0.0
