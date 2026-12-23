from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from math import hypot, inf

from ..ground import is_frame
from .limits import MOST_TEXTS
from .outline import Outline, Word


Words = dict[int, list[Word]]
FEWEST_STEPS_OF_A_LIST = 2           # from one control to the next, to know how long an item is


@dataclass(frozen=True)
class Alike:
    """The controls that share a name, by their numbers in the outline."""

    outline: Outline
    members: Sequence[int]
    frames: Sequence[list[float] | None]

    def held_by(self, numbers: range) -> int:
        """How many of the controls a part of the tree holds."""
        return bisect_left(self.members, numbers.stop) - bisect_left(self.members, numbers.start)

    def by_holder(self) -> dict[int, list[int]]:
        """The controls by the closest container that holds each one and another one."""
        found: defaultdict[int, list[int]] = defaultdict(list)
        for member in self.members:
            holders = (holder for holder in self.outline.above(member) if self.held_by(self.outline.inside(holder)) > 1)
            if (holder := next(holders, None)) is not None:
                found[holder].append(member)

        return found


Source = Callable[[Alike], Words]


def container(alike: Alike) -> Words:
    """The words of the largest container that holds only one control and is still one item."""
    return {member: _container(alike, member) for member in alike.members}


def beside(alike: Alike) -> Words:
    """The texts drawn in the same line as a control and closer to it than to the others."""
    found: defaultdict[int, list[Word]] = defaultdict(list)
    for holder, members in alike.by_holder().items():
        for word in _texts(alike.outline.words_in(alike.outline.inside(holder))):
            nearest = _nearest(word.frame, alike)
            if nearest in members:
                found[nearest].append(word)

    return found


def before(alike: Alike) -> Words:
    """The texts between the control before this one and this one, where each item is written before its control."""
    found: Words = {}
    for holder, members in alike.by_holder().items():
        found |= _before(alike, holder, frozenset(members))

    return found


SOURCES: tuple[Source, ...] = (container, beside, before)


def has_text(words: Sequence[Word]) -> bool:
    """Whether a part of the page says something itself, and not only the names of its controls."""
    return bool(_texts(words))


def _container(alike: Alike, member: int) -> list[Word]:
    outline, found = alike.outline, []
    for holder in outline.above(member):
        numbers = outline.inside(holder)
        if alike.held_by(numbers) > 1:
            break

        words = [word for word in outline.words_in(numbers) if word.position != member]
        is_enough = has_text(found) and (len(alike.members) == 1 or len(words) > MOST_TEXTS)
        if is_enough:
            break

        found = words

    return found


def _before(alike: Alike, holder: int, members: frozenset[int]) -> Words:
    children = alike.outline.children(holder)
    holding = [index for index, child in enumerate(children) if alike.held_by(child)]
    after = _texts_of(alike.outline, children[holding[-1] + 1:])        # out of view, of items whose control is not listed
    if not _texts_of(alike.outline, children[:holding[0]]):
        return {}
    if any(word.is_in_view for word in after) and not _is_nearer_the_next(alike, children, holding):
        return {}

    starts = [_start_of_the_first(holding), *(index + 1 for index in holding)]

    return {member: _texts_of(alike.outline, children[start:index])
            for start, index in zip(starts, holding) for member in members.intersection(children[index])}


def _is_nearer_the_next(alike: Alike, children: Sequence[range], holding: Sequence[int]) -> bool:
    """Whether what is written between two controls is drawn closer to the second one, for most of many.

    The edge of the window may leave the words of the last item in view and its control out of it.
    """
    frames = dict(zip(alike.members, alike.frames, strict=True))
    drawn = [next(frames[member] for member in alike.members if member in children[index]) for index in holding]
    votes = [_leans(_texts_of(alike.outline, children[earlier + 1:later]), before, after)
             for (earlier, later), (before, after) in zip(pairwise(holding), pairwise(drawn), strict=True)]

    return len(votes) >= FEWEST_STEPS_OF_A_LIST and sum(votes) * 2 > len(votes)


def _leans(words: Sequence[Word], before: list[float] | None, after: list[float] | None) -> bool:
    placed = [word.frame for word in words if is_frame(word.frame)]
    if not placed or not is_frame(before) or not is_frame(after):
        return False

    return sum(_apart(frame, after) for frame in placed) < sum(_apart(frame, before) for frame in placed)


def _apart(one: list[float], other: list[float]) -> float:
    across = max(0.0, other[0] - one[0] - one[2], one[0] - other[0] - other[2])
    down = max(0.0, other[1] - one[1] - one[3], one[1] - other[1] - other[3])

    return hypot(across, down)


def _start_of_the_first(holding: Sequence[int]) -> int:
    """Where the first of many items begins, as long as the others: before it is a heading, or items out of view."""
    steps = [later - earlier for earlier, later in pairwise(holding)]
    if len(steps) < FEWEST_STEPS_OF_A_LIST:
        return 0

    usual, times = Counter(steps).most_common(1)[0]
    is_a_list = usual > 1 and times * 2 > len(steps)

    return max(0, holding[0] + 1 - usual) if is_a_list else 0


def _texts(words: Sequence[Word]) -> list[Word]:
    names = {word.text.casefold() for word in words if word.is_name}

    return [word for word in words if not word.is_name and word.text.casefold() not in names]


def _texts_of(outline: Outline, parts: Sequence[range]) -> list[Word]:
    return [word for part in parts for word in _texts(outline.words_in(part))]


def _nearest(frame: list[float] | None, alike: Alike) -> int | None:
    """The control in the line of a text that is the closest one to it."""
    gaps = [(_gap(frame, other), member) for member, other in zip(alike.members, alike.frames, strict=True)]
    gap, member = min(gaps)

    return member if gap < inf else None


def _gap(text: list[float] | None, control: list[float] | None) -> float:
    if not is_frame(text) or not is_frame(control) or not _share_a_line(text, control):
        return inf

    return max(0.0, control[0] - text[0] - text[2], text[0] - control[0] - control[2])


def _share_a_line(text: list[float], control: list[float]) -> bool:
    shared = min(text[1] + text[3], control[1] + control[3]) - max(text[1], control[1])

    return shared >= min(text[3], control[3]) / 2
