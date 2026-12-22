import pytest

from runtime import ground, pointrules, pointwords, surfacewords, vision
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import FAILED, STALE, Executor

FRAME = [0.0, 0.0, 800.0, 800.0]


def _snapshot() -> Snapshot:
    surface = Element(1, "AXImage", "canvas", "", frame=FRAME, seen=True)

    return Snapshot(app={"pid": 7}, elements=[surface])


def _judge(line: str, reading: pointwords.Under, snapshot: Snapshot | None = None) -> pointrules.Judged:
    snapshot = snapshot or _snapshot()

    return pointrules.judge(parse_line(line), snapshot, snapshot.get(1), None, read=lambda *_: reading)


def test_a_longer_ocr_word_does_not_hide_a_send_button() -> None:
    judged = _judge("press #1 100 100", pointwords.Under(words="Sender", name="Send"))

    assert judged.risk.kind == "send"


class GuardedExecutor(Executor):
    def _do_press(self, *args: object) -> None:
        pytest.fail("An unverified point reached the click path")


def test_a_changed_live_name_invalidates_approval_even_with_identical_pixels() -> None:
    names = iter(("Send", "Delete"))
    executor = GuardedExecutor(None, "direct", dry_run=True,
                               read_point=lambda *_: pointwords.Under(words="Draft", name=next(names)))
    executor.dry_run = False

    outcome = executor._run(parse_line("press #1 100 100"), _snapshot(), "en")

    assert outcome.status == STALE


def test_a_drop_is_judged_by_the_destination_accessibility_name() -> None:
    snapshot = _snapshot()
    snapshot.add([Element(2, "AXButton", "button", "Delete", frame=[90, 90, 20, 20])])

    judged = _judge("drag #1 20 20 100 100", pointwords.Under(words="Draft"), snapshot)

    assert judged.risk.kind == "delete"


@pytest.mark.parametrize("attribute", ["seen", "offscreen"])
def test_unverified_controls_cannot_name_a_blank_point(attribute: str) -> None:
    snapshot = _snapshot()
    snapshot.add([Element(2, "AXButton", "button", "Draft", frame=[90, 90, 20, 20], **{attribute: True})])

    judged = _judge("press #1 100 100", pointwords.Under(), snapshot)

    assert judged.risk.ask == pointrules.UNSEEN


def test_the_executor_explains_invalid_points_in_the_session_language() -> None:
    executor = GuardedExecutor(None, dry_run=True, read_point=lambda *_: pointwords.Under())
    executor.dry_run = False

    outcome = executor._run(parse_line("press #1 900 200"), _snapshot(), "es")

    assert outcome.status == FAILED and outcome.detail == ground.explain("outside_the_element", "es")


def test_a_blank_square_canvas_cannot_receive_an_automatic_drop() -> None:
    snapshot = _snapshot()
    snapshot.get(1).seen = False

    judged = _judge("drag #1 450 650 450 450", pointwords.Under(), snapshot)

    assert judged.risk.ask == pointrules.UNSEEN


def test_a_point_on_the_next_controls_edge_is_outside() -> None:
    assert not ground.relative(FRAME, (800, 100)).is_grounded


def test_a_short_drag_checks_the_release_name_too() -> None:
    snapshot = _snapshot()
    snapshot.add([Element(2, "AXButton", "button", "Delete", frame=[101, 90, 20, 20])])

    judged = _judge("drag #1 100 100 103 100", pointwords.Under(words="Draft"), snapshot)

    assert judged.risk.kind == "delete"


def test_benign_text_cannot_resolve_overlapping_controls_in_strict_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    snapshot = _snapshot()
    snapshot.add([Element(index, "AXButton", "button", name, frame=[90, 90, 20, 20])
                  for index, name in enumerate(("Delete", "Draft"), start=2)])

    judged = _judge("press #1 100 100", pointwords.Under(words="Draft"), snapshot)

    assert judged.failure == ground.explain("ambiguous")


def test_an_invalid_drawn_box_cannot_be_pressed() -> None:
    assert surfacewords.named([("Draft", [0, 0, float("nan"), 20])], {"draft"}) is None


class Picture:
    size = (800, 800)


def test_a_named_identifier_does_not_press_an_unrelated_drawn_word() -> None:
    assert surfacewords.named([("Move", [10, 10, 30, 20])], {"move", "e4"}) is None


@pytest.mark.parametrize("grid", [(0, 800), (float("inf"), 800), (800,)])
def test_invalid_model_grids_are_rejected_before_scaling(grid: tuple[float, ...]) -> None:
    located = vision.point_at(_snapshot(), None, "Draft", grab=lambda _: (Picture(), FRAME),
                              locate=lambda *_: ((50, 50), grid), allowed=lambda: True, nameless=lambda *_: True)

    assert located is None
