from __future__ import annotations

from dataclasses import dataclass

from runtime.host import recognition
from runtime.host.levels import Label


@dataclass(frozen=True)
class FakePoint:
    x: float
    y: float


@dataclass(frozen=True)
class FakeSize:
    width: float
    height: float


@dataclass(frozen=True)
class FakeRectangle:
    origin: FakePoint
    size: FakeSize

    def boundingBox(self) -> FakeRectangle:
        return self


LINE_BOX = FakeRectangle(FakePoint(0.25, 0.25), FakeSize(0.5, 0.125))
WORD_BOX = FakeRectangle(FakePoint(0.125, 0.375), FakeSize(0.25, 0.125))


class RecordingCandidate:
    def __init__(self, text: str, word_boxes: dict[tuple[int, int], FakeRectangle]) -> None:
        self.text = text
        self.word_boxes = word_boxes
        self.range_calls: list[tuple[int, int]] = []

    def string(self) -> str:
        return self.text

    def confidence(self) -> float:
        return 0.9

    def boundingBoxForRange_error_(self, range_: tuple[int, int],
                                   error: object) -> tuple[FakeRectangle | None, object]:
        self.range_calls.append(range_)
        return self.word_boxes.get(range_), error


class FakeObservation:
    def __init__(self, candidate: RecordingCandidate | None, box: FakeRectangle) -> None:
        self.candidate = candidate
        self.box = box

    def topCandidates_(self, maximum: int) -> list[RecordingCandidate]:
        return [] if self.candidate is None else [self.candidate]

    def boundingBox(self) -> FakeRectangle:
        return self.box


def make_options(max_words_per_line: int = 8) -> recognition._RecognitionOptions:
    return recognition._RecognitionOptions(image=object(), languages=None, min_confidence=0.4,
                                          max_words_per_line=max_words_per_line,
                                          level=recognition.FAST_LEVEL)


def recognize(original: str, word_boxes: dict[tuple[int, int], FakeRectangle],
              max_words_per_line: int = 8) -> tuple[list[Label], RecordingCandidate]:
    candidate = RecordingCandidate(original, word_boxes)
    labels = recognition._labels_from_observation(
        FakeObservation(candidate, LINE_BOX), make_options(max_words_per_line))
    return labels, candidate


def test_word_ranges_use_utf16_offsets_with_leading_and_trailing_whitespace() -> None:
    labels, candidate = recognize("  Open File  ", {(2, 4): WORD_BOX, (7, 4): WORD_BOX})

    assert labels == [("Open File", [0.25, 0.625, 0.5, 0.125]),
                      ("Open", [0.125, 0.5, 0.25, 0.125]),
                      ("File", [0.125, 0.5, 0.25, 0.125])]
    assert candidate.range_calls == [(2, 4), (7, 4)]


def test_word_ranges_count_supplementary_characters_before_words() -> None:
    labels, candidate = recognize("  😀 Open File  ", {(5, 4): WORD_BOX, (10, 4): WORD_BOX})

    assert labels == [("😀 Open File", [0.25, 0.625, 0.5, 0.125]),
                      ("Open", [0.125, 0.5, 0.25, 0.125]),
                      ("File", [0.125, 0.5, 0.25, 0.125])]
    assert candidate.range_calls == [(5, 4), (10, 4)]


def test_word_ranges_measure_supplementary_characters_inside_words() -> None:
    labels, candidate = recognize("  𝄞File Send  ", {(2, 6): WORD_BOX, (9, 4): WORD_BOX})

    assert labels == [("𝄞File Send", [0.25, 0.625, 0.5, 0.125]),
                      ("𝄞File", [0.125, 0.5, 0.25, 0.125]),
                      ("Send", [0.125, 0.5, 0.25, 0.125])]
    assert candidate.range_calls == [(2, 6), (9, 4)]


def test_duplicate_words_use_each_occurrence_utf16_range() -> None:
    labels, candidate = recognize("  File File Open  ",
                                  {(2, 4): WORD_BOX, (7, 4): WORD_BOX, (12, 4): WORD_BOX})

    assert labels == [("File File Open", [0.25, 0.625, 0.5, 0.125]),
                      ("File", [0.125, 0.5, 0.25, 0.125]),
                      ("File", [0.125, 0.5, 0.25, 0.125]),
                      ("Open", [0.125, 0.5, 0.25, 0.125])]
    assert candidate.range_calls == [(2, 4), (7, 4), (12, 4)]


def test_multibyte_accented_words_keep_their_text_and_utf16_ranges() -> None:
    labels, candidate = recognize("  Canción rápida  ", {(2, 7): WORD_BOX, (10, 6): WORD_BOX})

    assert labels == [("Canción rápida", [0.25, 0.625, 0.5, 0.125]),
                      ("Canción", [0.125, 0.5, 0.25, 0.125]),
                      ("rápida", [0.125, 0.5, 0.25, 0.125])]
    assert candidate.range_calls == [(2, 7), (10, 6)]


def test_max_words_per_line_one_makes_no_word_geometry_calls() -> None:
    labels, candidate = recognize("  Open File  ", {}, max_words_per_line=1)

    assert labels == [("Open File", [0.25, 0.625, 0.5, 0.125])]
    assert candidate.range_calls == []
