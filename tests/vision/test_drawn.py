import io

import pytest

from runtime import pointrules, pointwords, vision
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot

FRAME = [0.0, 0.0, 200.0, 100.0]
POINT = (100.0, 50.0)


def test_a_blank_near_square_canvas_asks_before_a_click():
    surface = Element(1, "AXImage", "canvas", "", frame=[0.0, 0.0, 800.0, 770.0], seen=True)
    snapshot = Snapshot(app={"pid": 7}, elements=[surface])

    judged = pointrules.judge(parse_line("press #1 400 400"), snapshot, surface, None,
                              read=lambda *_: pointwords.Under())

    assert judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_drag_that_does_not_move_is_judged_as_a_click_on_what_is_there():
    surface = Element(1, "AXImage", "canvas", "", frame=[0.0, 0.0, 640.0, 480.0], seen=True)
    snapshot = Snapshot(app={"pid": 7}, elements=[surface])

    judged = pointrules.judge(parse_line("drag #1 100 100 100 100"), snapshot, surface, None,
                              read=lambda *_: pointwords.Under(words="Enviar"))

    assert judged.risk is not None and judged.risk.kind == "send"


# --------------------------------------------------------------------------- what is read
def _blank(width: int, height: int):
    pytest.importorskip("Quartz")
    import AppKit
    from PIL import Image
    encoded = io.BytesIO()
    Image.new("RGB", (width, height), (255, 255, 255)).save(encoded, format="PNG")
    return AppKit.NSBitmapImageRep.alloc().initWithData_(encoded.getvalue())


def _reader(boxes: list[tuple[str, list[float]]]):
    def read(image, languages=None, level=None) -> list[tuple[str, list[float]]]:
        return list(boxes)
    return read


def test_a_recognized_box_with_no_size_is_not_read():
    bitmap = _blank(200, 100)
    read = _reader([("Send", [0.5, 0.5, 0.0, 0.1]), ("Draft", [0.5, 0.5, 0.1, 0.0])])

    assert pointwords.words_at(0, POINT[0], POINT[1], window=(bitmap.CGImage(), FRAME), read=read) == ""


def test_a_well_shaped_box_is_still_read():
    bitmap = _blank(200, 100)
    read = _reader([("Send", [0.5, 0.5, 0.2, 0.1])])

    assert pointwords.words_at(0, POINT[0], POINT[1], window=(bitmap.CGImage(), FRAME), read=read) == "Send"


@pytest.mark.parametrize("answer", ["[160, 940, 120, 880]", "[120, 880, 120, 940]", "[120, 880, 160, 880]"])
def test_a_reversed_or_flat_box_is_not_a_point(answer: str):
    assert vision.parse_point(answer) is None


def test_a_well_ordered_box_still_names_its_centre():
    assert vision.parse_point("[120, 880, 160, 940]") == (140.0, 910.0)
