from __future__ import annotations

from types import SimpleNamespace

from PIL import Image

from runtime import look, surface
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.callrecord import OMITTED_PICTURE, call_record, planner_fields, record_call, tier_of
from runtime.executor import DONE, Result
from runtime.fast import config
from runtime.intelligence.catalog import FAST, THINKING
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Session
from runtime.session_types import Report
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels, picture_request


def test_a_report_entry_carries_the_counts_and_flags_of_the_call() -> None:
    entry = call_record(Call(provider="vendor", model="model", cached_tokens=9, elements_sent=4,
                             elements_dropped=3, cut=True, route="complex"))

    assert entry["cached_tokens"] == 9
    assert entry["elements_sent"] == 4
    assert entry["elements_dropped"] == 3
    assert entry["cut"] is True
    assert entry["picture_omitted"] is False
    assert entry["tier"] == ""


def test_a_tier_comes_from_the_route_only_when_the_route_names_one() -> None:
    assert tier_of(Call(route=FAST)) == FAST
    assert tier_of(Call(route=THINKING)) == THINKING
    assert tier_of(Call(route="complex")) == ""
    assert tier_of(Call()) == ""


def test_a_call_that_names_its_own_tier_keeps_it() -> None:
    assert tier_of(SimpleNamespace(tier=THINKING, route="complex")) == THINKING
    assert tier_of(SimpleNamespace(tier="", route=FAST)) == FAST


def test_a_planner_without_the_new_attributes_still_builds_a_row() -> None:
    older = SimpleNamespace(provider="vendor", model="model", ms_first_line=1.0, ms_total=2.0,
                            prompt_tokens=3, completion_tokens=4, cost_usd=0.5, text="ok", route="complex")

    entry = call_record(older)

    assert entry["cached_tokens"] == 0
    assert entry["elements_sent"] == 0
    assert entry["elements_dropped"] == 0
    assert entry["picture_omitted"] is False
    assert entry["cut"] is False
    assert entry["tier"] == ""


def test_a_turn_that_went_without_its_picture_is_not_counted() -> None:
    report = Report(lang="en", transcript="do the thing")
    report.pictures = 1

    record_call(report, Call(picture_omitted=True))

    assert report.pictures == 0
    assert report.picture_failures == [OMITTED_PICTURE]


def test_a_picture_that_was_sent_stays_counted_without_a_failure() -> None:
    report = Report(lang="en", transcript="do the thing")
    report.pictures = 1

    record_call(report, Call())

    assert report.pictures == 1
    assert report.picture_failures == []


def test_the_new_fields_are_counts_flags_and_a_tier_only() -> None:
    fields = planner_fields(Call(route=FAST))

    assert set(fields) == {"cached_tokens", "elements_sent", "elements_dropped", "picture_omitted", "cut", "tier"}
    assert all(isinstance(fields[name], int) for name in ("cached_tokens", "elements_sent", "elements_dropped"))
    assert all(isinstance(fields[name], bool) for name in ("picture_omitted", "cut"))
    assert fields["tier"] == FAST


def test_the_new_fields_never_carry_what_was_said_saw_or_typed() -> None:
    said = "open the private folder"
    entry = call_record(Call(provider="vendor", model="model", text=said, route="complex"))

    assert all(entry[name] != said for name in ("cached_tokens", "elements_sent", "elements_dropped",
                                                "picture_omitted", "cut", "tier"))


def board() -> Snapshot:
    """A bound browser canvas, the surface a turn is asked to work on by sight."""
    app = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
    frame = [100.0, 100.0, 600.0, 400.0]
    canvas = Element(1, "AXImage", "canvas", surface.surface_label(frame), frame=frame, handle="c", in_web=True)

    return Snapshot(app=app, window="Board", binding=BOARD, elements=[canvas])


class PictureOmittingPlanner:
    cloud = True
    sees_content = True
    route = ""

    def __init__(self) -> None:
        self.last = Call()

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        self.last = Call(provider="vendor", model="model", picture_omitted=picture is not None)
        yield parse_line("done")


class Hands:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()

    def run(self, action, snap, lang, wait=True) -> Result:
        return Result(DONE, action.line())

    def pump(self, seconds: float) -> None:
        return None


class PlanningSession(Session):
    def _write(self, rep: Report) -> None:
        return None


def test_a_session_never_counts_a_turn_whose_picture_was_left_out(monkeypatch) -> None:
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})
    snapshot = board()
    reader = PictureReader(snapshot)
    pixels = WindowPixels(snapshot.app["pid"], Image.new("RGB", (1600, 1200), "white"), [0.0, 0.0, 800.0, 600.0])
    session = PlanningSession(PictureOmittingPlanner(), Hands(), reader, log=lambda *_: None,
                              watch_factory=lambda: None)
    session.picture_request = picture_request(reader, pixels, look.is_enabled)

    report = session.handle("press the tool", "en")

    assert report.brain_calls[-1]["picture_omitted"] is True
    assert report.pictures == 0
    assert OMITTED_PICTURE in report.picture_failures
