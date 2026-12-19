import io

import pytest

from runtime import ground, groundboard, pointrules, pointwords, vision
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot

# A board drawn in a page or over a picture is not always pixel square: this one is a little taller
# than it is wide, so its cells must be measured on each axis on its own.
BOARD = [0.0, 0.0, 800.0, 760.0]
FRAME = [0.0, 0.0, 200.0, 100.0]
POINT = (100.0, 50.0)


def white_labels(frame: list[float], files: str = "abc", ranks: str = "876") -> list[tuple[str, list[float]]]:
    """File and rank labels drawn along the bottom and the left edge of a white-at-bottom board."""
    cell_x, cell_y = frame[2] / groundboard.BOARD_SIDES, frame[3] / groundboard.BOARD_SIDES
    drawn = [(letter, [frame[0] + index * cell_x + 5, frame[1] + 7 * cell_y + 5, 10.0, 10.0])
             for index, letter in enumerate(files)]
    drawn += [(rank, [frame[0] + 5, frame[1] + index * cell_y + 5, 10.0, 10.0])
              for index, rank in enumerate(ranks)]
    return drawn


# ------------------------------------------------------------------- a board close to square
def test_a_frame_close_to_square_can_hold_a_board():
    assert groundboard.is_board_frame([0.0, 0.0, 800.0, 800.0]) is True
    assert groundboard.is_board_frame(BOARD) is True
    assert groundboard.is_board_frame([0.0, 0.0, 1000.0, 600.0]) is False
    assert groundboard.is_board_frame([0.0, 0.0, 0.0, 800.0]) is False
    assert groundboard.is_board_frame(None) is False


def test_a_near_square_board_uses_each_axis_for_its_own_cells():
    grounded = groundboard.board_square(BOARD, "h8", white_labels(BOARD))

    assert grounded.is_grounded
    assert grounded.point == groundboard.square_point(BOARD, "h8", True)
    assert grounded.point == (750.0, 47.5)


def test_a_frame_too_far_from_square_is_not_a_board():
    wide = [0.0, 0.0, 1000.0, 600.0]

    assert groundboard.board_square(wide, "e4", white_labels(wide)).reason == "not_a_board"


def test_the_reason_a_place_is_not_a_board_is_told_in_the_language_asked_for():
    assert "tablero" in ground.explain("not_a_board", "es")
    assert "board" in ground.explain("not_a_board", "en")


# ------------------------------------------------------------------------ unique visible evidence
def test_a_repeated_label_does_not_establish_orientation():
    assert groundboard.orientation(white_labels(BOARD, files="aba")) is None


def test_labels_from_another_board_do_not_ground_a_square():
    other = white_labels([900.0, 0.0, 800.0, 800.0])

    assert not groundboard.board_square(BOARD, "e4", other).is_grounded


def test_a_destination_needs_exactly_one_square_reading():
    labels = white_labels(BOARD)
    centre = groundboard.square_point(BOARD, "e4", True)

    assert groundboard.destination(BOARD, labels, (centre, "e4")).is_grounded
    assert groundboard.destination(BOARD, labels, (centre, "e4 | d4")).reason == "destination_unknown"


def test_a_reading_far_from_the_square_centre_is_not_trusted():
    labels = white_labels(BOARD)
    elsewhere = groundboard.square_point(BOARD, "a1", True)

    assert groundboard.destination(BOARD, labels, (elsewhere, "e4")).reason == "destination_unknown"


# ----------------------------------------------------------------------- a click on a point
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
