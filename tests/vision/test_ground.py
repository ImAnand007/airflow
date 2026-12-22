import io

import pytest

from runtime import ground, pointrules, pointwords, pointer, vision
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot

FRAME = [0.0, 0.0, 200.0, 100.0]


# ------------------------------------------------------------------------- a point and a frame
def test_a_frame_needs_four_finite_numbers_with_a_size():
    assert ground.is_frame([0.0, 0.0, 100.0, 50.0]) is True
    assert ground.is_frame([0.0, 0.0, 0.0, 50.0]) is False
    assert ground.is_frame([0.0, float("nan"), 100.0, 50.0]) is False
    assert ground.is_frame([0.0, 0.0, 100.0]) is False
    assert ground.is_frame(None) is False


def test_a_point_counted_from_an_element_lands_on_the_screen():
    assert ground.relative([100.0, 100.0, 40.0, 20.0], (10, 10)).point == (110.0, 110.0)


def test_a_point_outside_its_element_is_not_grounded():
    outside = ground.relative([100.0, 100.0, 40.0, 20.0], (60, 10))

    assert (outside.is_grounded, outside.reason) == (False, "outside_the_element")


def test_a_point_that_is_not_two_finite_numbers_is_not_grounded():
    assert ground.relative([0.0, 0.0, 40.0, 20.0], (float("inf"), 1)).reason == "not_a_number"
    assert ground.screen([0.0, 0.0, 40.0, 20.0], ("left", 1)).reason == "not_a_number"


def test_an_element_without_a_place_is_not_grounded():
    assert ground.relative(None, (1, 1)).reason == "no_bounds"


def test_a_point_outside_the_window_is_not_grounded():
    assert ground.screen([0.0, 0.0, 100.0, 100.0], (140.0, 10.0)).reason == "outside_the_window"


# --------------------------------------------------------------------------------- a name anchor
def surface_element() -> Element:
    return Element(1, "AXImage", "canvas", "drawing surface 600 wide 400 high", frame=[0.0, 0.0, 600.0, 400.0], seen=True)


def test_a_name_anchor_is_the_smallest_named_control_at_a_point():
    snap = Snapshot(app={"pid": 7}, elements=[
        surface_element(),
        Element(2, "AXGroup", "button", "Toolbar", frame=[100.0, 100.0, 200.0, 40.0]),
        Element(3, "AXButton", "button", "Enviar", frame=[120.0, 110.0, 60.0, 30.0])])

    assert ground.anchor_label(snap, (140.0, 120.0)) == "Enviar"


def test_a_surface_is_never_a_name_anchor():
    snap = Snapshot(app={"pid": 7}, elements=[surface_element()])

    assert ground.anchor_label(snap, (300.0, 200.0)) == ""


def test_two_controls_of_the_same_size_at_a_point_are_not_told_apart():
    snap = Snapshot(app={"pid": 7}, elements=[
        Element(2, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 60.0, 30.0]),
        Element(3, "AXButton", "button", "Cancelar", frame=[100.0, 100.0, 60.0, 30.0])])

    assert ground.anchor_label(snap, (120.0, 110.0)) == ""


def test_the_words_at_a_point_and_its_name_anchor_are_judged_together():
    assert ground.name_of("Draft", "Enviar") == "Draft | Enviar"
    assert ground.name_of("", "Enviar") == "Enviar"
    assert ground.name_of("Draft | Enviar", "Enviar") == "Draft | Enviar"
    assert ground.name_of("Draft", "") == "Draft"


def test_the_reason_a_place_is_not_used_is_told_in_the_language_asked_for():
    assert "ventana" in ground.explain("outside_the_window", "es")
    assert "window" in ground.explain("outside_the_window", "en")
    assert ground.explain("no_such_reason") == "no_such_reason"


# ---------------------------------------------------------------- the rules, at the dispatch
def no_words(reader, pid, x, y, **kwargs) -> pointwords.Under:
    return pointwords.Under()


def test_a_point_outside_its_element_fails_with_the_grounded_explanation():
    snap = Snapshot(app={"pid": 7}, elements=[surface_element()])

    judged = pointrules.judge(parse_line("press #1 700 200"), snap, snap.get(1), None, read=no_words)

    assert judged.failure == ground.explain("outside_the_element")


def test_a_point_with_no_words_but_a_name_anchor_is_judged_by_the_anchor():
    snap = Snapshot(app={"pid": 7}, elements=[
        surface_element(),
        Element(2, "AXButton", "button", "Cancelar", frame=[100.0, 100.0, 80.0, 30.0])])

    judged = pointrules.judge(parse_line("press #1 140 115"), snap, snap.get(1), None, read=no_words)

    assert judged.risk is None and judged.snapshot.get(1).label == "Cancelar"


def test_a_risky_name_anchor_at_a_point_still_needs_a_confirmation():
    snap = Snapshot(app={"pid": 7}, elements=[
        surface_element(),
        Element(2, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0])])

    judged = pointrules.judge(parse_line("press #1 140 115"), snap, snap.get(1), None, read=no_words)

    assert judged.risk is not None and judged.risk.kind == "send"


def test_overlapping_anchors_are_refused_in_strict_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_STRICT", "1")
    snap = Snapshot(app={"pid": 7}, elements=[
        surface_element(),
        Element(2, "AXButton", "button", "Cancelar", frame=[100.0, 100.0, 80.0, 30.0]),
        Element(3, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0])])

    judged = pointrules.judge(parse_line("press #1 140 115"), snap, snap.get(1), None, read=no_words)

    assert judged.failure == ground.explain("ambiguous")


def test_a_reading_that_is_not_two_finite_coordinates_is_dropped():
    recorder = pointer.PointerRecorder(Hand((float("nan"), 0.0)), clock=lambda: 1.0)

    recorder.record()

    assert len(recorder.trail) == 0


def test_a_finite_reading_is_kept():
    recorder = pointer.PointerRecorder(Hand((5.0, 6.0)), clock=lambda: 2.0)

    recorder.record()

    assert len(recorder.trail) == 1


class Hand:
    def __init__(self, position):
        self.position_value = position

    def position(self):
        return self.position_value


def _cg_image(width: int, height: int):
    """A real bitmap, so the real crop of a point runs; only what is read is faked."""
    pytest.importorskip("Quartz")
    import AppKit
    from PIL import Image
    encoded = io.BytesIO()
    Image.new("RGB", (width, height), (255, 255, 255)).save(encoded, format="PNG")
    return AppKit.NSBitmapImageRep.alloc().initWithData_(encoded.getvalue()).CGImage()


def test_the_name_accessibility_gives_a_point_is_carried_beside_the_words():
    image = _cg_image(200, 100)
    under = pointwords.under(None, 7, 100.0, 50.0, grab=lambda pid: (image, FRAME),
                             read=lambda *a, **k: [("Send", [0.5, 0.5, 0.2, 0.1])],
                             allowed=lambda: True, name=lambda *a: "Enviar")

    assert (under.words, under.name) == ("Send", "Enviar")


def test_a_point_with_no_words_falls_back_to_the_name_accessibility_gives_it():
    image = _cg_image(200, 100)
    under = pointwords.under(None, 7, 100.0, 50.0, grab=lambda pid: (image, FRAME), read=lambda *a, **k: [],
                             allowed=lambda: True, name=lambda *a: "Enviar")

    assert (under.words, under.name) == ("Enviar", "Enviar")


class FakeImage:
    size = (992, 576)


def test_a_point_the_model_gives_off_the_window_is_not_pointed_at():
    snap = Snapshot(app={"pid": 7}, elements=[])

    el = vision.point_at(snap, object(), "tocá el tacho", grab=lambda pid: (FakeImage(), [100.0, 50.0, 1200.0, 700.0]),
                         locate=lambda image, target: ((float("nan"), 47.0), (992.0, 576.0)),
                         nameless=lambda reader, pid, x, y: True, allowed=lambda: True)

    assert el is None
