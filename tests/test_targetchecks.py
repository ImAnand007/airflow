import pytest

from runtime import droprisk, ground, groundboard, pointrules, pointwords
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.safety import classify

SIDE = 800.0


def surface(frame: list[float], label: str = "drawing surface") -> Element:
    return Element(1, "AXImage", "canvas", label, frame=frame, seen=True)


def white_labels(frame: list[float], files: str = "abcd", ranks: str = "8765") -> list[tuple[str, list[float]]]:
    """The file and rank labels of a white-at-bottom board, drawn along the bottom and the left."""
    cell_x, cell_y = frame[2] / groundboard.BOARD_SIDES, frame[3] / groundboard.BOARD_SIDES
    drawn = [(letter, [frame[0] + index * cell_x + 4, frame[1] + 7 * cell_y + 4, 10.0, 10.0])
             for index, letter in enumerate(files)]
    drawn += [(rank, [frame[0] + 4, frame[1] + (groundboard.BOARD_SIDES - int(rank)) * cell_y + 4, 10.0, 10.0])
              for rank in ranks]
    return drawn


def black_labels(frame: list[float]) -> list[tuple[str, list[float]]]:
    """The same board seen from the other side: files h to a left to right, ranks 1 to 8 top down."""
    cell_x, cell_y = frame[2] / groundboard.BOARD_SIDES, frame[3] / groundboard.BOARD_SIDES
    drawn = [(letter, [frame[0] + (7 - index) * cell_x + 4, frame[1] + 7 * cell_y + 4, 10.0, 10.0])
             for index, letter in enumerate("abcdefgh")]
    drawn += [(str(number), [frame[0] + 4, frame[1] + (number - 1) * cell_y + 4, 10.0, 10.0])
              for number in range(1, 9)]
    return drawn


# ---------------------------------------------------------- ambiguous or missing name anchors
def test_two_controls_that_share_a_name_are_one_anchor_not_a_tie() -> None:
    same = [Element(2, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0]),
            Element(3, "AXStaticText", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0])]
    snap = Snapshot(app={"pid": 7}, elements=same)

    assert ground.anchor_label(snap, (140.0, 115.0)) == "Enviar"


def test_two_controls_with_different_names_at_a_point_are_still_a_tie() -> None:
    different = [Element(2, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0]),
                 Element(3, "AXButton", "button", "Cancelar", frame=[100.0, 100.0, 80.0, 30.0])]
    snap = Snapshot(app={"pid": 7}, elements=different)

    assert ground.anchor_label(snap, (140.0, 115.0)) == ""


def test_a_point_covered_by_two_same_named_controls_is_judged_by_that_name() -> None:
    board = surface([0.0, 0.0, 600.0, 400.0])
    first = Element(2, "AXButton", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0])
    second = Element(3, "AXStaticText", "button", "Enviar", frame=[100.0, 100.0, 80.0, 30.0])
    snap = Snapshot(app={"pid": 7}, elements=[board, first, second])

    judged = pointrules.judge(parse_line("press #1 140 115"), snap, board, None, read=lambda *_: pointwords.Under())

    assert judged.failure == "" and judged.risk is not None and judged.risk.what == "Enviar"


# ---------------------------------------------------------------- repeating unverified drag
def test_an_offset_drop_over_nothing_is_not_verified() -> None:
    source = Element(1, "AXRow", "row", "file.txt", frame=[10, 10, 50, 30], handle="source")
    action = Action("drag", target=1, dx=500, dy=500)

    assert droprisk.offset_matches(action, _finder(source), _finder(source)) is False


def test_an_offset_drop_that_still_lands_on_its_named_folder_is_verified() -> None:
    source = Element(1, "AXRow", "row", "file.txt", frame=[10, 10, 50, 30], handle="source")
    folder = Element(2, "AXRow", "row", "Downloads", frame=[210, 10, 50, 30], handle="folder")
    action = Action("drag", target=1, dx=200, dy=0)

    assert droprisk.offset_matches(action, _finder(source, folder), _finder(source, folder)) is True


def _finder(*elements: Element) -> Snapshot:
    return Snapshot(app={"bundle_id": "com.apple.finder"}, elements=list(elements))


def test_an_offset_installation_drop_still_asks() -> None:
    source = Element(1, "AXRow", "row", "Example.app", frame=[10, 10, 50, 30])
    folder = Element(2, "AXRow", "row", "Applications", frame=[110, 10, 50, 30])

    risk = classify(Action("drag", target=1, dx=100, dy=0), _finder(source, folder))

    assert risk is not None and risk.kind == "install"


def test_a_named_installation_drop_still_asks() -> None:
    source = Element(1, "AXRow", "row", "Example.app", frame=[10, 10, 50, 30])
    folder = Element(2, "AXRow", "row", "Aplicaciones", frame=[110, 10, 50, 30])

    risk = classify(Action("drag", target=1, target2=2), _finder(source, folder))

    assert risk is not None and risk.kind == "install"


# ------------------------------------------------------------------------ flipped orientation
def test_the_other_side_of_the_board_grounds_the_mirror_square() -> None:
    frame = [0.0, 0.0, SIDE, SIDE]

    found = groundboard.board_square(frame, "a1", black_labels(frame))

    assert found.is_grounded and found.point == groundboard.square_point(frame, "a1", False)
    assert found.point != groundboard.square_point(frame, "a1", True)


def test_a_board_with_labels_stacked_on_the_wrong_axes_is_not_a_board() -> None:
    frame = [0.0, 0.0, SIDE, SIDE]
    rotated = [(letter, [frame[0] + 4, frame[1] + index * 100 + 4, 10.0, 10.0]) for index, letter in enumerate("abc")]
    rotated += [(rank, [frame[0] + index * 100 + 4, frame[1] + 4, 10.0, 10.0]) for index, rank in enumerate("876")]

    assert not groundboard.board_square(frame, "e4", rotated).is_grounded


# ----------------------------------------------------------------------------- bad geometry
def test_a_scaled_board_measures_each_axis_on_its_own() -> None:
    frame = [0.0, 0.0, 640.0, 608.0]

    found = groundboard.board_square(frame, "h8", white_labels(frame))

    assert found.is_grounded and found.point == groundboard.square_point(frame, "h8", True)


def test_repeated_labels_do_not_establish_orientation() -> None:
    frame = [0.0, 0.0, SIDE, SIDE]

    assert groundboard.orientation(white_labels(frame, files="abc", ranks="878")) is None


def test_a_point_off_the_board_never_names_a_square() -> None:
    frame = [0.0, 0.0, SIDE, SIDE]
    labels = white_labels(frame)
    centre = groundboard.square_point(frame, "e4", True)
    far = (centre[0] + SIDE, centre[1])

    assert groundboard.destination(frame, labels, (far, "e4")).reason == "destination_unknown"


# -------------------------------------------------------------------- a board carries a name
def test_a_board_with_a_drawn_word_but_no_square_is_confirmed() -> None:
    board = surface([0.0, 0.0, SIDE, SIDE])
    snap = Snapshot(app={"pid": 7}, elements=[board])

    judged = pointrules.judge(parse_line("press #1 400 400"), snap, board, None,
                              read=lambda *_: pointwords.Under(words="Pieza"))

    assert judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_board_drag_with_a_drawn_word_but_no_square_is_confirmed() -> None:
    board = surface([0.0, 0.0, SIDE, SIDE])
    snap = Snapshot(app={"pid": 7}, elements=[board])

    judged = pointrules.judge(parse_line("drag #1 200 200 500 500"), snap, board, None,
                              read=lambda *_: pointwords.Under(words="Pieza"))

    assert judged.risk is not None and judged.risk.ask == pointrules.UNSEEN


def test_a_verified_square_is_named_in_the_question() -> None:
    board = surface([0.0, 0.0, SIDE, SIDE])
    snap = Snapshot(app={"pid": 7}, elements=[board])
    labels = white_labels([0.0, 0.0, SIDE, SIDE])

    def reading(*_args: object, **_kwargs: object) -> pointwords.Under:
        return pointwords.Under(name="e4", labels=labels)

    judged = pointrules.judge(parse_line("press #1 450 450"), snap, board, None, read=reading)

    assert judged.failure == "" and judged.risk is not None and "e4" in judged.risk.what


@pytest.mark.parametrize("square", ["a1", "h8"])
def test_a_point_at_a_square_centre_matches_a_scaled_board(square: str) -> None:
    frame = [120.0, 40.0, 800.0, 760.0]
    labels = white_labels(frame)
    centre = groundboard.square_point(frame, square, True)

    assert groundboard.destination(frame, labels, (centre, square)).is_grounded
