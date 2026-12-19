from __future__ import annotations

from . import ground

# A drawn board (a chess board) is eight files of eight ranks: the files are letters left to right
# and the ranks numbers, with "a1" the white corner nearest the person who plays white. Which way a
# board faces cannot be assumed from its picture: the same eight by eight grid is a mirror image
# seen from the other side, and a square grounded against the wrong facing is the mirror square.
FILE_LETTERS = "abcdefgh"
RANK_NUMBERS = "12345678"
BOARD_SIDES = len(FILE_LETTERS)
# Labels of each kind read on the board before its facing is trusted: with two, one misread label
# can flip the whole board.
LABELS_FOR_ORIENTATION = 3
Labels = list[tuple[str, list[float]]]
MAX_CENTER_ERROR_IN_CELLS = 0.25
# A board drawn on a page or over a picture is not always pixel square: a frame within this share of
# square is still read as a board, with each axis measured on its own. Anything further from square
# is a picture with words on it, not a board.
BOARD_ASPECT_TOLERANCE = 0.08


def is_board_frame(frame: object) -> bool:
    """Whether a frame could hold an eight by eight board: a place on the screen, close to square."""
    if not ground.is_frame(frame):
        return False
    width, height = frame[2], frame[3]
    return abs(width - height) <= BOARD_ASPECT_TOLERANCE * max(width, height)


def _cell_sides(frame: ground.Frame) -> tuple[float, float]:
    """The width and the height of one cell of a board, each measured on its own axis."""
    return frame[2] / BOARD_SIDES, frame[3] / BOARD_SIDES


def square_of(name: str) -> tuple[int, int] | None:
    """The file and rank of a board square named the algebraic way ("e4"), each counted from zero."""
    text = name.strip().lower() if isinstance(name, str) else ""
    if len(text) != 2:
        return None
    file_index, rank_index = FILE_LETTERS.find(text[0]), RANK_NUMBERS.find(text[1])
    return (file_index, rank_index) if file_index >= 0 and rank_index >= 0 else None


def square_point(frame: ground.Frame, square: str, is_white_at_bottom: bool) -> ground.Point | None:
    """The centre on the screen of a named square of a board whose frame is known; None when either
    the name or the frame is not one."""
    found = square_of(square)
    if found is None or not ground.is_frame(frame):
        return None

    file_index, rank_index = found
    column = file_index if is_white_at_bottom else BOARD_SIDES - 1 - file_index
    row = BOARD_SIDES - 1 - rank_index if is_white_at_bottom else rank_index
    side_x, side_y = _cell_sides(frame)
    return frame[0] + (column + 0.5) * side_x, frame[1] + (row + 0.5) * side_y


def orientation(labels: list[tuple[str, list[float]]]) -> bool | None:
    """Which way a board faces, read from the file and rank labels drawn on it: True for white at
    the bottom, False for black at the bottom, None when the labels do not prove it.

    White at the bottom means the file letters run a to h from left to right and the rank numbers
    run 8 to 1 from top to bottom. Too few labels of either kind, or labels that do not run in one
    direction, leave the facing unknown: nothing is clicked on a board that cannot be told apart
    from its mirror.
    """
    files = _labelled(labels, FILE_LETTERS, 0)
    ranks = _labelled(labels, RANK_NUMBERS, 1)
    if len(files) < LABELS_FOR_ORIENTATION or len(ranks) < LABELS_FOR_ORIENTATION:
        return None

    white = _runs(files, ascending=True) and _runs(ranks, ascending=False)
    black = _runs(files, ascending=False) and _runs(ranks, ascending=True)
    if white == black:
        return None
    return white


def board_square(frame: ground.Frame, square: str, labels: Labels) -> ground.Grounded:
    """The point of a named square of a drawn board, or why it is not acted on."""
    if not ground.is_frame(frame):
        return ground.Grounded(False, "no_bounds")
    if square_of(square) is None:
        return ground.Grounded(False, "not_a_square")
    if not is_board_frame(frame):
        return ground.Grounded(False, "not_a_board")
    facing = orientation(labels)
    if facing is None or not _aligned(frame, labels, facing):
        return ground.Grounded(False, "orientation_unknown")

    point = square_point(frame, square, facing)
    if point is None:
        return ground.Grounded(False, "not_a_square")
    return ground.Grounded(True, point=point, square=square.strip().lower())


def _labelled(labels: list[tuple[str, list[float]]], alphabet: str, axis: int) -> list[tuple[int, float]]:
    """The labels of one kind that have a place, as (index in the alphabet, position along the axis)."""
    out = []
    for text, frame in labels:
        folded = text.strip().lower()
        if len(folded) == 1 and folded in alphabet and ground.is_frame(frame):
            out.append((alphabet.index(folded), frame[axis] + frame[axis + 2] / 2))
    return out


def _runs(labels: list[tuple[int, float]], ascending: bool) -> bool:
    """Whether the labels, ordered along their axis, run strictly one way in the alphabet."""
    if len({position for _, position in labels}) != len(labels):
        return False

    indexes = [index for index, _ in sorted(labels, key=lambda pair: pair[1])]
    steps = [second - first for first, second in zip(indexes, indexes[1:])]
    return all(step > 0 for step in steps) if ascending else all(step < 0 for step in steps)


def _aligned(frame: ground.Frame, labels: Labels, white: bool) -> bool:
    side_x, side_y = _cell_sides(frame)
    sides = (side_x, side_y)
    for text, box in labels:
        symbol = text.strip().lower()
        if len(symbol) != 1 or symbol not in FILE_LETTERS + RANK_NUMBERS:
            continue
        if not ground.is_frame(box) or not ground.inside(frame, box[:2]):
            return False

        axis = 0 if symbol in FILE_LETTERS else 1
        index = (FILE_LETTERS, RANK_NUMBERS)[axis].index(symbol)
        expected = index if white == (axis == 0) else BOARD_SIDES - 1 - index
        start = (box[axis] - frame[axis]) / sides[axis]
        end = start + box[axis + 2] / sides[axis]
        if start < expected or end > expected + 1:
            return False
        other = 1 - axis
        across_start = (box[other] - frame[other]) / sides[other]
        across_end = across_start + box[other + 2] / sides[other]
        if across_end > BOARD_SIDES or not (across_end <= 1 or across_start >= BOARD_SIDES - 1):
            return False

    return True


def destination(frame: ground.Frame, labels: Labels, reading: tuple[ground.Point, str]) -> ground.Grounded | None:
    """Require independent square and axis evidence on a suspected board."""
    point, words = reading
    squares = {name.strip().lower() for name in words.split(" | ") if square_of(name) is not None}
    if not squares:
        files = _labelled(labels, FILE_LETTERS, 0)
        ranks = _labelled(labels, RANK_NUMBERS, 1)
        if files and ranks:
            return ground.Grounded(False, "destination_unknown")
        if max(len(files), len(ranks)) >= LABELS_FOR_ORIENTATION:
            return ground.Grounded(False, "orientation_unknown")
        return None
    if len(squares) != 1:
        return ground.Grounded(False, "destination_unknown")

    square = board_square(frame, squares.pop(), labels)
    if square.point is None:
        return square

    tolerance_x, tolerance_y = (side * MAX_CENTER_ERROR_IN_CELLS for side in _cell_sides(frame))
    if abs(point[0] - square.point[0]) > tolerance_x or abs(point[1] - square.point[1]) > tolerance_y:
        return ground.Grounded(False, "destination_unknown")

    return square
