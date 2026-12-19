from __future__ import annotations

from collections.abc import Sequence

Label = tuple[str, list[float]]

_MAXIMUM_ROW_CENTER_OFFSET = 0.25


def row_aligned_texts(ordered_labels: Sequence[Label]) -> list[str] | None:
    """Return non-blank texts in row-aligned order only when that order differs from y-order.

    Args:
        ordered_labels: Labels already sorted top to bottom.
    """
    vertical_order = [index for index, (text, _) in enumerate(ordered_labels) if text.strip()]
    if len(vertical_order) < 2:
        return None

    row_order = _row_order(ordered_labels, vertical_order)
    if row_order == vertical_order:
        return None

    return [ordered_labels[index][0] for index in row_order]


def _row_order(ordered_labels: Sequence[Label], vertical_order: list[int]) -> list[int]:
    rows = _rows(ordered_labels, vertical_order)
    ordered: list[int] = []
    for row in rows:
        ordered.extend(sorted(row, key=lambda index: _horizontal_key(ordered_labels[index])))

    return ordered


def _rows(ordered_labels: Sequence[Label], vertical_order: list[int]) -> list[list[int]]:
    rows: list[list[int]] = []
    for index in vertical_order:
        if rows and _is_same_row(ordered_labels[rows[-1][0]][1], ordered_labels[index][1]):
            rows[-1].append(index)
            continue

        rows.append([index])

    return rows


def _is_same_row(first: list[float], second: list[float]) -> bool:
    first_height = first[3]
    second_height = second[3]
    if first_height <= 0 or second_height <= 0:
        return False

    try:
        first_center = first[1] + first_height / 2
        second_center = second[1] + second_height / 2
        tolerance = _MAXIMUM_ROW_CENTER_OFFSET * min(first_height, second_height)
        return abs(first_center - second_center) <= tolerance
    except OverflowError:
        return True


def _horizontal_key(entry: Label) -> tuple[float, float]:
    geometry = entry[1]

    return geometry[0], geometry[1]
