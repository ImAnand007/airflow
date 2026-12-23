from __future__ import annotations

from collections.abc import Generator, Iterable, Iterator
from contextlib import closing, nullcontext
from dataclasses import replace
from typing import TYPE_CHECKING

from ..actions import Action

if TYPE_CHECKING:
    from ..pictureencoding import Picture


def in_the_window(lines: Iterable[Action], picture: Picture | None) -> Iterable[Action]:
    """The lines of a reply, with a place given by where it is on the piece under the window as the place it shows.

    The numbers on the piece are those of the window, but a model may count from the corner of all it was sent instead:
    a place lower than the window can only be one of those.
    """
    if picture is None or picture.closer is None:
        return lines

    return _placed(lines, picture)


def _placed(lines: Generator[Action] | Iterable[Action], picture: Picture) -> Iterator[Action]:
    with closing(lines) if isinstance(lines, Generator) else nullcontext():
        for action in lines:
            yield replace(action, start=_place(action.start, picture), end=_place(action.end, picture),
                          points=tuple(_place(point, picture) for point in action.points))


def _place(point: tuple[int, int] | None, picture: Picture) -> tuple[int, int] | None:
    if point is None or point[1] < picture.height:
        return point

    return picture.closer.place_of(point[0], point[1] - picture.height) or point
