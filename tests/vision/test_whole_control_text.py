from __future__ import annotations

from collections.abc import Sequence

import pytest

from runtime import vision
from runtime.axtree import Snapshot

FRAME = [100.0, 200.0, 1000.0, 800.0]
APP = {"pid": 7, "bundle_id": "org.example.editor", "name": "Editor"}

ENGLISH_COMPOUND = [
    ("Save As", [0.1, 0.1, 0.3, 0.08]),
    ("Delete account", [0.1, 0.3, 0.3, 0.08]),
]
SPANISH_COMPOUND = [
    ("Guardar como", [0.1, 0.1, 0.3, 0.08]),
    ("Eliminar cuenta", [0.1, 0.3, 0.3, 0.08]),
]
INDEPENDENT = [("Delete", [0.4, 0.6, 0.2, 0.1])]
SPANISH_INDEPENDENT = [("Eliminar", [0.4, 0.6, 0.2, 0.1])]


class SplittingReader:
    def __init__(self, lines: Sequence[tuple[str, list[float]]]) -> None:
        self.lines = lines
        self.requests: list[int] = []

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        self.requests.append(max_words_per_line)
        found: list[tuple[str, list[float]]] = []
        for text, box in self.lines:
            found.append((text, list(box)))
            words = text.split()
            if not 2 <= len(words) <= max_words_per_line:
                continue
            found.extend((word, list(box)) for word in words if len(word) >= 3)

        return found


def grab(pid: int) -> tuple[object, list[float]]:
    return object(), list(FRAME)


def placed(box: list[float]) -> list[float]:
    x, y, width, height = box

    return [round(FRAME[0] + x * FRAME[2], 1), round(FRAME[1] + y * FRAME[3], 1),
            round(width * FRAME[2], 1), round(height * FRAME[3], 1)]


@pytest.mark.parametrize(("lines", "expected"), [
    (ENGLISH_COMPOUND, ["Save As", "Delete account"]),
    (SPANISH_COMPOUND, ["Guardar como", "Eliminar cuenta"]),
])
def test_a_compound_menu_label_is_added_whole_without_its_individual_words(
    lines: list[tuple[str, list[float]]], expected: list[str]
) -> None:
    snapshot = Snapshot(app=dict(APP))
    reader = SplittingReader(lines)

    added = vision.augment(snapshot, grab=grab, read=reader, allowed=lambda: True)

    assert added == len(expected)
    assert [element.label for element in snapshot.elements] == expected
    assert reader.requests == [1]


@pytest.mark.parametrize(("lines", "expected"), [
    ([*ENGLISH_COMPOUND, *INDEPENDENT], ["Save As", "Delete account", "Delete"]),
    ([*SPANISH_COMPOUND, *SPANISH_INDEPENDENT], ["Guardar como", "Eliminar cuenta", "Eliminar"]),
])
def test_an_independent_single_word_control_remains_at_its_own_place(
    lines: list[tuple[str, list[float]]], expected: list[str]
) -> None:
    snapshot = Snapshot(app=dict(APP))
    reader = SplittingReader(lines)

    added = vision.augment(snapshot, grab=grab, read=reader, allowed=lambda: True)

    assert added == len(expected)
    assert [element.label for element in snapshot.elements] == expected
    assert snapshot.elements[-1].frame == placed(lines[-1][1])
    assert reader.requests == [1]
