from __future__ import annotations

import pytest

from runtime import ocrprivacy, ocrrows

BOX_HEIGHT = 0.05
JITTERED_BOXES = [
    ("word", [0.5, 0.100, 0.2, BOX_HEIGHT]),
    ("pass", [0.1, 0.101, 0.2, BOX_HEIGHT]),
]


@pytest.mark.parametrize(
    "labels",
    [
        JITTERED_BOXES,
        list(reversed(JITTERED_BOXES)),
    ],
)
def test_row_aligned_split_word_is_rejected_in_either_input_order(
    labels: list[tuple[str, list[float]]],
) -> None:
    assert ocrprivacy.has_sensitive_labels(labels)


@pytest.mark.parametrize(
    "labels",
    [
        [
            ("pass", [0.1, 0.101, 0.2, BOX_HEIGHT]),
            ("wo", [0.3, 0.100, 0.2, BOX_HEIGHT]),
            ("rd", [0.5, 0.101, 0.2, BOX_HEIGHT]),
        ],
        [
            ("rd", [0.5, 0.101, 0.2, BOX_HEIGHT]),
            ("wo", [0.3, 0.100, 0.2, BOX_HEIGHT]),
            ("pass", [0.1, 0.101, 0.2, BOX_HEIGHT]),
        ],
    ],
)
def test_row_aligned_split_fragments_are_rejected_in_either_input_order(
    labels: list[tuple[str, list[float]]],
) -> None:
    assert ocrprivacy.has_sensitive_labels(labels)


def test_row_aligned_texts_are_returned_only_when_the_order_changes() -> None:
    assert ocrrows.row_aligned_texts(JITTERED_BOXES) == ["pass", "word"]

    unchanged = [("pass", [0.1, 0.100, 0.2, BOX_HEIGHT]), ("word", [0.5, 0.101, 0.2, BOX_HEIGHT])]
    assert ocrrows.row_aligned_texts(unchanged) is None


def test_unaligned_cross_line_ordering_is_unchanged() -> None:
    labels = [
        ("word", [0.5, 0.100, 0.2, BOX_HEIGHT]),
        ("pass", [0.1, 0.160, 0.2, BOX_HEIGHT]),
    ]

    assert not ocrprivacy.has_sensitive_labels(labels)
    assert not ocrprivacy.has_sensitive_labels(list(reversed(labels)))


def test_row_aligned_reordering_does_not_flag_benign_words() -> None:
    labels = [
        ("world", [0.5, 0.100, 0.2, BOX_HEIGHT]),
        ("hello", [0.1, 0.101, 0.2, BOX_HEIGHT]),
    ]

    assert not ocrprivacy.has_sensitive_labels(labels)
    assert not ocrprivacy.has_sensitive_labels(list(reversed(labels)))


def test_row_aligned_reordering_does_not_join_words_from_right_to_left_order() -> None:
    labels = [
        ("word", [0.1, 0.100, 0.2, BOX_HEIGHT]),
        ("pass", [0.5, 0.101, 0.2, BOX_HEIGHT]),
    ]

    assert not ocrprivacy.has_sensitive_labels(labels)
    assert not ocrprivacy.has_sensitive_labels(list(reversed(labels)))


def test_boxes_without_positive_height_are_not_row_aligned() -> None:
    labels = [
        ("word", [0.5, 0.100, 0.2, 0.0]),
        ("pass", [0.1, 0.101, 0.2, 0.0]),
    ]

    assert not ocrprivacy.has_sensitive_labels(labels)
    assert not ocrprivacy.has_sensitive_labels(list(reversed(labels)))


def test_malformed_labels_still_block_before_row_alignment() -> None:
    labels = [
        ("word", [0.5, 0.100, 0.2, BOX_HEIGHT]),
        ("pass", [0.1, 0.101, float("nan"), BOX_HEIGHT]),
    ]

    assert ocrprivacy.has_sensitive_labels(labels)


@pytest.mark.parametrize(
    "geometry",
    [
        [10**400, 0.100, 0.2, BOX_HEIGHT],
        [0.1, 10**400, 0.2, BOX_HEIGHT],
        [0.1, 0.100, 10**400, BOX_HEIGHT],
        [0.1, 0.100, 0.2, 10**400],
        [0.1, 0.100, 0.2, -(10**400)],
    ],
)
def test_huge_integer_geometry_fails_closed_without_overflow(geometry: list[float]) -> None:
    labels = [
        ("word", [0.5, 0.100, 0.2, BOX_HEIGHT]),
        ("pass", geometry),
    ]

    assert ocrprivacy.has_sensitive_labels(labels)
