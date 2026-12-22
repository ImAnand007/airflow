"""Why a wanted picture was not taken, and how long each attempt took."""
import pytest

from runtime import look
from runtime.fast import config
from runtime.lookidentity import BUDGET_SPENT, IDENTITY_CHANGED, NOT_CAPTURED, NOT_PERMITTED
from runtime.picturebudget import PictureBudget
from runtime.session_types import Report
from tests.vision.test_lookidentity_cheap import CountingScreen, window


@pytest.fixture(autouse=True)
def non_strict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})


class FailingScreen(CountingScreen):
    """A screen whose grab itself fails."""

    def grab(self, context: object) -> tuple[object, list[float] | None]:
        self.grabs += 1
        return None, None


def test_a_refused_identity_is_reported_as_identity() -> None:
    request = look.PictureRequest(CountingScreen(holds=False), PictureBudget())

    assert request.take(window()) is None
    assert look.why_not_taken(request) == IDENTITY_CHANGED


def test_a_failed_grab_is_reported_as_capture() -> None:
    request = look.PictureRequest(FailingScreen(), PictureBudget())

    assert request.take(window()) is None
    assert look.why_not_taken(request) == NOT_CAPTURED


def test_a_grab_that_fails_once_is_tried_again_for_the_round() -> None:
    class BlinkingScreen(FailingScreen):
        def grab(self, context: object) -> tuple[object, list[float] | None]:
            return super().grab(context) if not self.grabs else CountingScreen.grab(self, context)

    screen = BlinkingScreen()

    assert look.PictureRequest(screen, PictureBudget()).take_reusing(window()) is not None
    assert screen.grabs == 2


def test_without_consent_the_reason_is_permission() -> None:
    screen = CountingScreen()
    screen.enabled = False
    request = look.PictureRequest(screen, PictureBudget())

    assert request.take(window()) is None
    assert look.why_not_taken(request) == NOT_PERMITTED


def test_a_spent_budget_is_reported_as_budget() -> None:
    request = look.PictureRequest(CountingScreen(), PictureBudget(0))

    assert request.take(window()) is None
    assert look.why_not_taken(request) == BUDGET_SPENT


def test_a_take_records_a_timing_breakdown() -> None:
    request = look.PictureRequest(CountingScreen(), PictureBudget())
    request.take(window())

    timing = request.timings[-1]

    assert timing.capture_ms >= 0 and timing.encode_ms >= 0
    assert timing.total_ms == round(timing.verify_ms + timing.capture_ms + timing.encode_ms, 1)


def test_the_report_keeps_picture_timings() -> None:
    assert Report("en", "").picture_ms == []
