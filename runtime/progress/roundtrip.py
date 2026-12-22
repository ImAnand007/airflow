from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..actions import Action
from ..actiontiming import EFFECT_VERBS, extract_verb
from ..longtask import MAX_REPEATS, is_wait
from ..snapshot import Snapshot
from . import places
from .atlas import Atlas
from .effectmark import ENTRY_SEPARATOR
from .gestures import Sample
from .identity import Identities
from .places import FOCUS, Place, Slot
from .refusals import Refusals
from .returns import Returns
from .screen import Screen
from .unfilled import UnfilledForms

GOING_ROUND = (
    "You are going in circles: {steps} keep bringing back the same screens, and only figures that move by themselves "
    "are new there. Opened so far in this task: {places}. What you look for is somewhere you have not opened yet, or "
    "takes other steps than these: think about where, and go there. If the task only waits for something to happen, "
    "wait instead.")
GO_ELSEWHERE = (
    "You are going in circles. Do none of the steps that the notes name for it in this reply, neither by name nor by "
    "point: they only lead back here. Another control or another place does what the command asks: choose it and go "
    "there. If the command only waits for something to happen, wait instead.")
UNNAMED_STEPS = "your last {count} steps"
UNNAMED_PLACES = "only those screens"
OPENING_VERBS = frozenset({"key", "menu", "open", "open_app", "open_path", "open_url", "press"})
FEWEST_IDLE_ROUNDS = MAX_REPEATS - 1     # of the compared rounds, how many must have moved nothing
FEWEST_WAITS = MAX_REPEATS - 1           # one between each round and the next
MOST_PLACES = 20
NAME_CHARACTERS = 40
CONTROL = re.compile(r'\((\w+ ".*)"\)$')


@dataclass(frozen=True)
class Visit:
    operation: int
    place: Place
    name: str
    is_after_wait: bool
    has_seen_the_one_before: bool     # a reply runs steps on a read that does not show yet what the last one did

    def repeats(self, other: Visit) -> bool:
        """Whether this is the same step done on the same place, both on a read of it."""
        same = (self.operation, self.place.words) == (other.operation, other.place.words)

        return same and self.has_seen_the_one_before and other.has_seen_the_one_before


class RoundTrips:
    def __init__(self, request: str = "") -> None:
        self._atlas, self._forms, self._refusals = Atlas(request), UnfilledForms(), Refusals()
        self.returns = Returns()
        self.opened_new_place = self.is_left_for_a_wait = False
        self._visits: list[Visit] = []
        self._place: Place | None = None
        self._is_settled = self._has_unseen_step = False
        self._is_answered = False           # what was told once is not told again to a planner that chose to wait
        self._seen: set[int] = set()
        self._latest: dict[int, Place] = {}
        self._opened: dict[str, str] = {}
        self._pictures = Identities()
        self._detail: Sample | None = None
        self._drawing = 0
        self._own_movers: set[Slot] = set()
        self._moved_after: defaultdict[Slot, set[int]] = defaultdict(set)
        self._circle: tuple[Visit, ...] = ()

    @property
    def is_going_round(self) -> bool:
        """Whether the last steps went in a circle and nothing new came of any other step since."""
        return bool(self._circle)

    def observe(self, snapshot: Snapshot, screen: Screen, *, is_after_step: bool, uncalmed: Snapshot | None = None) -> int:
        """Compare a read with the ones of the same place before it.

        Args:
            snapshot: The read, with its clocks calmed.
            screen: The same read with what its own picture shows, if it has one.
            is_after_step: Whether a step ran since the read before.
            uncalmed: The read as it came, for the times it shows.

        Returns:
            How many steps the sequence that goes round took, or 0.
        """
        place, before = self._read(snapshot, screen), self._place
        self._place = place
        self._chart(uncalmed or snapshot, before, place)
        self._refusals.observe(snapshot, is_after_step=is_after_step, is_new_place=place.words not in self._seen)
        if before is not None and not is_after_step:
            self._note_what_moves_alone(before, place)
        self._is_settled, self._has_unseen_step = not is_after_step, False

        if place.words not in self._seen:
            self._open(place)
            return 0
        if not is_after_step:
            return 0

        if before is not None and before.words == place.words and self._has_moved_on(before, place):
            self._circle = ()
        width = self._width_of_the_round(place)
        if width:
            self._circle = tuple(self._visits[-width:])

        return width * MAX_REPEATS

    def add(self, action: Action, snapshot: Snapshot | None, history: Sequence[str], entry: int | None) -> None:
        """Remember a step that ran, the place it ran on and whether the planner waited before it."""
        if self._place is None:
            return

        self._forms.add(action)
        self._atlas.add(action, snapshot)
        self._refusals.add(action, snapshot)
        self._is_answered = False
        line = history[entry] if entry is not None else ""
        self._visits.append(Visit(places.operation(action, snapshot), self._place, _name(line),
                                  _has_waited(history[:entry]), not self._has_unseen_step))
        self._has_unseen_step = True

    def waits_between(self, steps: int) -> bool:
        """Whether the planner waited between the rounds of its last steps: that never ends a task, it is only told."""
        last = self._visits[-steps:] if steps else []
        has_waited = sum(visit.is_after_wait for visit in last) >= FEWEST_WAITS
        if has_waited and not self._circle:
            self._circle = tuple(last[-steps // MAX_REPEATS:])

        return has_waited

    def forget(self) -> None:
        """Start counting rounds again, keeping the places seen and what the planner has to be told."""
        self._visits.clear()
        self.opened_new_place = self.is_left_for_a_wait = False

    def notes(self, *, sees_content: bool = False) -> list[str]:
        """What the planner has to be told until it opens a place that is new to the task.

        Args:
            sees_content: Whether the planner may be told texts of the window, and not only names of controls.
        """
        if form := self._forms.notes():
            return form

        circle, is_answered, self._is_answered = self._tell_circle(), self._is_answered, True
        if is_answered:
            return circle
        if sees_content and self._refusals.is_told:
            return self._refusals.notes(self._atlas.find_sections())

        return [*circle, *self._atlas.notes(sees_content=sees_content)]

    def _tell_circle(self) -> list[str]:
        if not self.is_going_round:
            return []

        opened = ", ".join(list(self._opened.values())[-MOST_PLACES:]) or UNNAMED_PLACES
        names = dict.fromkeys(visit.name for visit in self._circle)
        steps = ", ".join(names) if all(names) else UNNAMED_STEPS.format(count=len(self._circle) * MAX_REPEATS)

        return [GOING_ROUND.format(steps=steps, places=opened)]

    def _read(self, snapshot: Snapshot, screen: Screen) -> Place:
        pixels, detail = screen.pixels, screen.detail
        if pixels and detail:
            pixels = places.blank_figures(pixels, snapshot, detail.surface.frame)
        if detail:
            self._drawing += self._detail is not None and self._detail.differs(detail)
            self._detail = detail

        return replace(places.read(snapshot), picture=self._pictures.picture(pixels), drawing=self._drawing)

    def _chart(self, snapshot: Snapshot, before: Place | None, place: Place) -> None:
        """Note a read for what is told of the places seen: a step that stays on its place opens none."""
        has_moved_place = before is not None and before.words != place.words
        earlier = self._latest.get(place.words)
        is_idle = earlier is not None and not self._has_moved(earlier, place)
        if has_moved_place:
            self._atlas.arrive(is_new=earlier is None, is_idle=is_idle)

        self._latest[place.words] = place
        step = self._visits[-1].name if self._visits else ""
        self.returns.observe(step, has_moved_place=has_moved_place, is_known=earlier is not None)
        self._forms.observe(place.words, snapshot, has_moved_place=has_moved_place, is_idle=is_idle)
        self._atlas.observe(place.words, snapshot, step)

    def _open(self, place: Place) -> None:
        self._seen.add(place.words)
        self._circle = ()
        self.opened_new_place = self.opened_new_place or bool(self._visits)
        name = self._visits[-1].name if self._visits else ""
        if name:
            self._opened.setdefault(places.without_figures(name), name)

    def _note_what_moves_alone(self, before: Place, after: Place) -> None:
        """Learn the figures that move with nothing done: one move may be the late effect of the last step."""
        if before.words != after.words:
            return

        for slot in before.moved(after):
            self._moved_after[slot].add(self._visits[-1].operation if self._visits else 0)
            if self._is_settled or len(self._moved_after[slot]) > 1:
                self._own_movers.add(slot)

    def _width_of_the_round(self, place: Place) -> int:
        for width in range(1, len(self._visits) // MAX_REPEATS + 1):
            if self._visits[-width].place.words == place.words and self._comes_to_nothing(width, place):
                return width

        return 0

    def _comes_to_nothing(self, width: int, place: Place) -> bool:
        """Whether the last rounds are the same steps on the same places, and most of them moved nothing.

        A figure that the steps move changes in every round; one that moves by itself also stays as it was.
        """
        steps = self._visits[-width * MAX_REPEATS:]
        if not all(step.repeats(later) for step, later in zip(steps, steps[width:])):
            return False

        shown = [*(step.place for step in steps), place]
        rounds = [shown[start:start + width] for start in range(0, len(shown), width)]
        idle = sum(self._is_same_round(earlier, later) for earlier, later in zip(rounds, rounds[1:]))

        return idle >= FEWEST_IDLE_ROUNDS

    def _is_same_round(self, earlier: list[Place], later: list[Place]) -> bool:
        """Whether two rounds showed the same.

        A round that stays on one place counts only where something moves by itself: without it, each of its steps is
        already told as one that changed nothing.
        """
        pairs = list(zip(earlier, later))
        if any(self._has_moved(before, after) for before, after in pairs):
            return False
        if len({place.words for place in earlier}) > 1:
            return True

        return self._shows_an_own_mover(later[0]) and any(before.is_pictured_with(after) for before, after in pairs)

    def _has_moved(self, before: Place, after: Place) -> bool:
        """Whether a figure that does not move by itself, or the picture, differs between two reads of one place."""
        is_redrawn = before.is_pictured_with(after) and before.picture != after.picture

        return is_redrawn or bool(before.moved(after) - self._own_movers)

    def _is_drawn_on(self, before: Place, after: Place) -> bool:
        """Whether a small mark was drawn that is no clock or other figure that moves by itself."""
        return before.drawing != after.drawing and not self._shows_an_own_mover(after)

    def _shows_an_own_mover(self, place: Place) -> bool:
        return place.has_clock or bool((self._own_movers & place.figures.keys()) - {FOCUS})

    def _has_moved_on(self, before: Place, after: Place) -> bool:
        """Whether a step that is not one of the circle did something to the place it was done on."""
        is_another = all(self._visits[-1].operation != visit.operation for visit in self._circle)

        return is_another and (self._has_moved(before, after) or self._is_drawn_on(before, after))


def is_told(notes: Sequence[str] | None) -> bool:
    """Whether the notes of a turn say that the task goes in circles: a page's text never starts one."""
    return any(note.startswith(GOING_ROUND.partition("{")[0]) for note in notes or ())


def _has_waited(history: Sequence[str]) -> bool:
    """Whether a wait is all that was told since the step before."""
    for line in reversed(history):
        if is_wait(line):
            return True
        if extract_verb(line) in EFFECT_VERBS:
            return False

    return False


def _name(line: str) -> str:
    """How a step reads without the number of its control, which belongs to another one by now."""
    step = line.partition(ENTRY_SEPARATOR)[0]
    if extract_verb(step) not in OPENING_VERBS:
        return ""

    control = CONTROL.search(step)
    if control is None:
        return "" if " #" in step else step[:NAME_CHARACTERS]

    return f'{control[1][:NAME_CHARACTERS].rstrip()}"'
