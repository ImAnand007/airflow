from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..steering.eyes import Eyes
from ..steering.guard import Guard
from . import words
from .enums import Outcome
from .keeper import Keeper
from .limits import (FIRST_ANSWER_IN_SECONDS, FIRST_OPENING_IN_SECONDS, LONGEST_FIRST_LOOK_IN_SECONDS,
                     LONGEST_LOOK_FOR_A_TURN_IN_SECONDS, MOST_FIRST_LOOKS, MOST_KEPT_A_TURN, SHARE_OF_A_NEW_TIME)
from .placer import Placer, Senses
from .plan import Plan, plan_for
from .schema import Ended, Place, Scene
from .standin import ENDS_KEEPING, StandIn

if TYPE_CHECKING:
    import numpy

    from ..steering.steering import Hands, Surface

MOVED_ON = frozenset({Outcome.TOO_LATE, Outcome.OTHER})      # another one comes down by now than the line was for


@dataclass
class Placing:
    """Places what comes down in the window of a request, and reads for each turn what there is to place and where."""

    stopped: Callable[[], bool]
    rest: Callable[[float], None]
    hands: Hands | None = field(default=None, init=False)        # what may send keys with no line for them
    _stand_in: StandIn | None = field(default=None, init=False)
    _seen_with: Eyes | None = field(default=None, init=False)
    _plan: Plan | None = field(default=None, init=False)
    _first_looks: int = field(default=0, init=False)
    _comes_down: bool = field(default=False, init=False)
    _keeper: Keeper | None = field(default=None, init=False)
    _opening: float = field(default=FIRST_OPENING_IN_SECONDS, init=False)     # from the end of a line to the next note
    _answer: float = field(default=FIRST_ANSWER_IN_SECONDS, init=False)       # and from that note to the next line
    _line_ended_at: float | None = field(default=None, init=False)
    _noted_at: float | None = field(default=None, init=False)
    fault: Exception | None = field(default=None, init=False)     # what broke while it placed with no line for it

    @property
    def is_known(self) -> bool:
        """Whether a space in which things come down was found in the window."""
        return self._stand_in is not None and self._stand_in.placer.reader.is_known

    @property
    def is_seen(self) -> bool:
        """Whether something came down in it when it was last looked at: slow steps leave the window still between them."""
        return self.is_known and self._comes_down

    @property
    def pile(self) -> numpy.ndarray | None:
        """Which cells are taken, as last seen."""
        return self._stand_in.placer.scene.pile if self.is_known and self._stand_in.placer.scene is not None else None

    def note(self, surface: Surface, left: float, line_of: Callable[[Sequence[tuple[int, int]]], str]) -> str:
        """What the planner is told of the window as it is now; empty when nothing was ever seen to come down in it.

        Args:
            surface: The part of the window to look at.
            left: Where the picture begins on the screen.
            line_of: The line for some places, each with its x in the picture and its quarter turns.
        """
        self.let_go()
        self._plan = None
        is_known = self.is_known
        if not is_known and self._first_looks >= MOST_FIRST_LOOKS:
            return ""

        self._first_looks += not is_known
        stand_in, now = self._stand_in_for(self.hands, surface), surface.eyes.clock()
        if self._line_ended_at is not None:
            self._opening += SHARE_OF_A_NEW_TIME * (now - self._line_ended_at - self._opening)
            self._line_ended_at = None
        scene = self._scene_to_plan_on(stand_in, is_known)
        self._comes_down, self._noted_at = scene is not None, surface.eyes.clock()
        placed, stand_in.placed = stand_in.placed, 0
        if not self.is_known:
            return ""

        placer, pile = stand_in.placer, self.pile
        rows = placer.fall.rows_a_second * self._answer
        self._plan = plan = plan_for(scene, placer.next_shape, rows) if scene is not None else None
        grid = placer.reader.grid
        self._keep(self._answer)

        def x_of(pixel: float) -> int:
            return round(surface.eyes.place_of((pixel, 0.0))[0] - left)

        sides = x_of(grid.left), x_of(grid.left + grid.columns * grid.cell)
        if plan is None:
            return words.of_nothing(pile, sides, placed)

        lines = [line_of([(x_of(grid.middle_of(fit.column, len(fit.shape[0]))), fit.turns) for fit in pair if fit is not None])
                 for pair in plan.places]

        return words.of(plan, sides, lines, placed)

    def take(self, hands: Hands, surface: Surface, places: Sequence[tuple[float, int]]) -> list[Ended]:
        """Place what comes down, one after the other; how each ended.

        What a place was named for may have landed by itself: then what comes down now goes where it fits best instead.

        Args:
            hands: What sends the keys.
            surface: The part of the window they come down in.
            places: For each, where its middle goes on the screen, and its quarter turns.
        """
        self.let_go()
        stand_in, plan, clock = self._stand_in_for(hands, surface), self._plan, surface.eyes.clock
        if self._noted_at is not None:
            self._answer += SHARE_OF_A_NEW_TIME * (clock() - self._noted_at - self._answer)
        self._plan, self.hands, self._noted_at = None, hands, None
        shapes, is_as_planned = plan.shapes if plan is not None else (), plan is None or stand_in.is_as_planned(plan)
        ended: list[Ended] = []
        for number, (x, turns) in enumerate(places):
            shape = shapes[number] if number < len(shapes) else None
            if is_as_planned:
                ended.append(stand_in.placer.place(Place(surface.eyes.pixel_of((x, 0.0))[0], turns, shape)))
                is_as_planned = ended[-1].outcome not in MOVED_ON
            if not is_as_planned:
                ended[number:] = [replace(stand_in.place(), is_instead=True)]
            if ended[-1].outcome is not Outcome.LANDED:
                break

        stand_in.placed, self._line_ended_at = 0, clock()
        if ended[-1].outcome not in ENDS_KEEPING:
            self._keep(self._opening + self._answer)

        return ended

    def let_go(self) -> None:
        """Stop placing with no line for it: the next line has come, or the request is over."""
        keeper, self._keeper = self._keeper, None
        if keeper is None:
            return

        if not keeper.stop():
            self._stand_in = None        # its thread still has it: what comes next begins with another one
        self.fault = self.fault or keeper.fault

    def _scene_to_plan_on(self, stand_in: StandIn, is_known: bool) -> Scene | None:
        """What the window shows, after what an answer would come too late for was placed."""
        placer = stand_in.placer
        scene = placer.look_for(LONGEST_LOOK_FOR_A_TURN_IN_SECONDS if is_known else LONGEST_FIRST_LOOK_IN_SECONDS)
        for _ in range(MOST_KEPT_A_TURN if self.hands is not None else 0):
            stand_in.line_at = placer.senses.clock() + self._answer
            if scene is None or not stand_in.has_to_place(scene):
                break
            with self.hands.focus_acting():
                stand_in.place()
            scene = placer.look_for(LONGEST_LOOK_FOR_A_TURN_IN_SECONDS)

        return scene

    def _keep(self, seconds: float) -> None:
        """Place what no line comes in time for until the next one, which is expected after these seconds."""
        if self.hands is not None and self.is_known:
            self._stand_in.line_at = self._stand_in.placer.senses.clock() + seconds
            self._keeper = Keeper(self.hands.focus_acting, self.stopped)
            self._keeper.start(self._stand_in)

    def _stand_in_for(self, hands: Hands | None, surface: Surface) -> StandIn:
        eyes = surface.eyes
        senses = Senses(eyes.look, hands._press if hands is not None else _sends_nothing, eyes.clock, self.rest,
                        Guard(self.stopped, surface.window.is_still, eyes.clock), eyes.box_of(surface.frame))
        if self._stand_in is None or self._seen_with != eyes:
            self._stand_in, self._seen_with = StandIn(Placer(senses)), eyes
        self._stand_in.placer.senses = senses

        return self._stand_in


def _sends_nothing(_: str) -> bool:
    return False
