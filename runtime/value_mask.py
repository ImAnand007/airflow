from __future__ import annotations

import heapq
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class LiteralMask:
    literal: str
    placeholder: str
    is_case_insensitive: bool


@dataclass(frozen=True)
class _PreparedMask:
    literal: str
    placeholder: str
    is_case_insensitive: bool
    folded_literal: str
    order: int


class _FoldedText:
    def __init__(self, text: str) -> None:
        self.original_count = len(text)
        self.is_identity = text.isascii()
        self.original_to_folded: list[int] = []
        self.folded_to_original: list[int] = []
        if self.is_identity:
            self.folded = text.casefold()
            return
        self.original_to_folded = [0] * (len(text) + 1)
        folded_parts: list[str] = []
        folded_length = 0
        for index, character in enumerate(text):
            folded_character = character.casefold()
            folded_parts.append(folded_character)
            folded_length += len(folded_character)
            self.original_to_folded[index + 1] = folded_length
        self.folded = "".join(folded_parts)
        self.folded_to_original = [-1] * len(self.folded)
        for index in range(len(text)):
            position = self.original_to_folded[index]
            if self.folded_to_original[position] == -1:
                self.folded_to_original[position] = index

    def find_next(self, mask: _PreparedMask, start: int) -> int | None:
        search_from = start if self.is_identity else self.original_to_folded[start]
        while True:
            position = self.folded.find(mask.folded_literal, search_from)
            if position == -1:
                return None
            original_start = self._match_start(mask, position)
            if original_start is not None:
                return original_start
            search_from = position + 1

    def _match_start(self, mask: _PreparedMask, folded_position: int) -> int | None:
        if self.is_identity:
            original_start = folded_position
        else:
            original_start = self.folded_to_original[folded_position]
            if original_start < 0:
                return None
        original_end = original_start + len(mask.literal)
        if original_end > self.original_count:
            return None
        folded_end = original_end if self.is_identity else self.original_to_folded[original_end]
        if folded_end != folded_position + len(mask.folded_literal):
            return None
        return original_start


class _ProtectedSpans:
    def __init__(self, protected_spans: Mapping[int, int]) -> None:
        ordered_spans = sorted(protected_spans.items())
        self.starts = [start for start, _ in ordered_spans]
        self.stops = dict(ordered_spans)
        self.max_stops: list[int] = []
        running_max = -1
        for _, stop in ordered_spans:
            running_max = max(running_max, stop)
            self.max_stops.append(running_max)

    def next_start(self, index: int) -> int | None:
        position = bisect_left(self.starts, index)
        if position == len(self.starts):
            return None
        return self.starts[position]

    def stop_at(self, start: int) -> int:
        return self.stops[start]

    def crosses(self, start: int, end: int) -> bool:
        position = bisect_left(self.starts, end)
        if position == 0:
            return False
        return self.max_stops[position - 1] > start


class _LiteralSearcher:
    def __init__(self, text: str, masks: Sequence[LiteralMask]) -> None:
        self.text = text
        self.masks = _prepare_masks(masks)
        has_case_insensitive = any(mask.is_case_insensitive for mask in self.masks)
        self.folded = _FoldedText(text) if has_case_insensitive else None
        self.heap: list[tuple[int, int, int, _PreparedMask]] = []
        for mask in self.masks:
            self.advance(mask, 0)

    def next_candidate(self, cursor: int) -> tuple[int, _PreparedMask] | None:
        while self.heap:
            position, _, _, mask = self.heap[0]
            if position >= cursor:
                return position, mask
            heapq.heappop(self.heap)
            self.advance(mask, cursor)
        return None

    def take(self, mask: _PreparedMask, cursor: int) -> None:
        heapq.heappop(self.heap)
        self.advance(mask, cursor)

    def advance(self, mask: _PreparedMask, cursor: int) -> None:
        position = self._find_next(mask, cursor)
        if position is not None:
            heapq.heappush(self.heap, (position, -len(mask.literal), mask.order, mask))

    def _find_next(self, mask: _PreparedMask, start: int) -> int | None:
        if not mask.is_case_insensitive:
            position = self.text.find(mask.literal, start)
            return None if position == -1 else position
        if self.folded is None:
            return None
        return self.folded.find_next(mask, start)


def _prepare_masks(masks: Sequence[LiteralMask]) -> list[_PreparedMask]:
    prepared: list[_PreparedMask] = []
    seen: set[tuple[bool, str, int]] = set()
    for order, mask in enumerate(masks):
        if not mask.literal:
            continue
        folded_literal = mask.literal.casefold() if mask.is_case_insensitive else mask.literal
        key = (mask.is_case_insensitive, folded_literal, len(mask.literal))
        if key in seen:
            continue
        seen.add(key)
        prepared.append(_PreparedMask(
            mask.literal, mask.placeholder, mask.is_case_insensitive, folded_literal, order
        ))
    prepared.sort(key=lambda mask: len(mask.literal), reverse=True)
    return prepared


def hide_literals(
    text: str,
    masks: Sequence[LiteralMask],
    protected_spans: Mapping[int, int],
) -> str:
    """Replace literals outside protected placeholder spans in one pass, longest first."""
    if not text or not masks:
        return text

    searcher = _LiteralSearcher(text, masks)
    if not searcher.masks:
        return text

    spans = _ProtectedSpans(protected_spans)
    pieces: list[str] = []
    cursor = 0
    while cursor < len(text):
        next_span_start = spans.next_start(cursor)
        if next_span_start == cursor:
            span_end = spans.stop_at(cursor)
            pieces.append(text[cursor:span_end])
            cursor = span_end
            continue

        candidate = searcher.next_candidate(cursor)
        if candidate is None:
            stop = next_span_start if next_span_start is not None else len(text)
            pieces.append(text[cursor:stop])
            cursor = stop
            continue

        position, mask = candidate
        if next_span_start is not None and next_span_start <= position:
            pieces.append(text[cursor:next_span_start])
            cursor = next_span_start
            continue

        pieces.append(text[cursor:position])
        cursor = position
        match_end = position + len(mask.literal)
        if spans.crosses(position, match_end):
            pieces.append(text[position])
            cursor += 1
        else:
            pieces.append(mask.placeholder)
            cursor = match_end
        searcher.take(mask, cursor)

    return "".join(pieces)
