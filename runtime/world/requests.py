from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace

from ..actions import Action
from .fields import PLACEHOLDER, fill
from .phrasing import captured, template
from .schema import Episode, Request, Skill


def with_request(requests: tuple[Request, ...], new: Request, skills: Mapping[str, Skill]) -> tuple[Request, ...]:
    """The requests with this one last, in place of the one with the same words, unless that one is shorter.

    One that also opens its app stays as it is: it only was in front already this time. One with a skill that
    is no longer trusted never stays. The same words said in front of another app are another request.
    """
    rivals = [request for request in requests if _is_rival(request, new, skills)]
    trusted = [rival for rival in rivals if all(skills[line.text or ""].is_trusted for line in _runs(rival))]
    latest = new
    for same in trusted[:1]:
        if _does_the_same(same, new):
            latest = replace(same, wins=same.wins + 1)
        elif same.wins and _length(same, skills) < _length(new, skills):
            latest = same

    return (*(request for request in requests if request not in rivals), latest)


def still_right(requests: tuple[Request, ...], episode: Episode,
                lines: Sequence[Action | None]) -> tuple[Request, ...]:
    """The requests without one that ran for this sentence and did not carry it out by itself.

    Args:
        requests: What is known so far.
        episode: The task that ended well.
        lines: The lines that do each part of it again, None for a part that nothing does.
    """
    ran = {line.text for line in episode.ran}
    done = [line for line in lines if line is None or line.verb == "run"]

    def is_outgrown(request: Request) -> bool:
        if ran.isdisjoint(line.text for line in _runs(request)):
            return False

        return _said_again(request, episode) not in (None, done)

    return tuple(request for request in requests if not is_outgrown(request))


def is_alone(line: Action, requests: tuple[Request, ...], episode: Episode) -> bool:
    """Whether this sentence is a known request that one `run` line carries out."""
    return any(_said_again(request, episode) == [replace(line, raw="")] for request in requests)


def is_same_place(one: Request, other: Request, skills: Mapping[str, Skill]) -> bool:
    """Whether both requests can be meant with the same app in front: one that opens its app can with any."""
    places = {_place(one, skills), _place(other, skills)}

    return len(places) == 1 or "" in places


def _said_again(request: Request, episode: Episode) -> list[Action] | None:
    """The `run` lines of a request with the values of this sentence, or None when it says something else."""
    values = captured(request.ask, episode.request, episode.lang) if request.lang == episode.lang else None

    return None if values is None else [fill(line, values) for line in _runs(request)]


def _runs(request: Request) -> list[Action]:
    return [line for line in request.lines if line.verb == "run"]


def _is_rival(request: Request, new: Request, skills: Mapping[str, Skill]) -> bool:
    return _words(request) == _words(new) and is_same_place(request, new, skills)


def _place(request: Request, skills: Mapping[str, Skill]) -> str:
    """The app that has to be in front for a request, "" for one that opens it."""
    first = request.lines[0]

    return "" if first.verb == "open_app" else skills[first.text or ""].app


def _words(request: Request) -> tuple[object, ...]:
    return request.lang, template(request.ask)[0]


def _does_the_same(same: Request, new: Request) -> bool:
    """Whether a request has the lines of the new one, with nothing before them but the opening of an app."""
    extra = len(same.lines) - len(new.lines)
    is_only_opening = all(line.verb == "open_app" for line in same.lines[:max(extra, 0)])

    return extra >= 0 and is_only_opening and _program(same)[extra:] == _program(new)


def _length(request: Request, skills: Mapping[str, Skill]) -> int:
    return sum(len(skills[line.text or ""].steps) for line in _runs(request))


def _program(request: Request) -> tuple[Action, ...]:
    """The lines of a request with its holes numbered: a skill that was renamed since is still the same."""
    numbers = {name: str(place) for place, name in enumerate(template(request.ask)[1])}

    return tuple(replace(line, arguments=tuple(PLACEHOLDER.sub(lambda hole: numbers[hole[1]], argument)
                                               for argument in line.arguments)) for line in request.lines)
