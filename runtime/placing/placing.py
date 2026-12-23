from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from ..steering.eyes import Eyes
from ..steering.guard import Guard
from . import words
from .enums import Outcome
from .limits import (LONGEST_FIRST_LOOK_IN_SECONDS, LONGEST_LOOK_FOR_A_TURN_IN_SECONDS, MOST_FIRST_LOOKS,
                     MOST_KEPT_A_TURN)
from .keeper import Keeper
from .placer import ENDS_KEEPING, Placer, Senses
from .plan import Plan, plan_for, rows_left
from .schema import Ended, Place, Scene

if TYPE_CHECKING:
    import numpy

    from ..steering.steering import Hands, Surface


@dataclass
class Placing:
    """Places what comes down in the window of a request, and reads for each turn what there is to place and where."""

    stopped: Callable[[], bool]
    rest: Callable[[float], None]
    _placer: Placer | None = field(default=None, init=False)
    _seen_with: Eyes | None = field(default=None, init=False)
    _plan: Plan | None = field(default=None, init=False)
    _first_looks: int = field(default=0, init=False)
    _comes_down: bool = field(default=False, init=False)
    _keeper: Keeper | None = field(default=None, init=False)
    hands: Hands | None = field(default=None, init=False)        # what sent the keys of the last line that placed

    @property
    def is_known(self) -> bool:
        """Whether a space in which things come down was found in the window."""
        return self._placer is not None and self._placer.reader.is_known

    @property
    def is_seen(self) -> bool:
        """Whether something came down in it when it was last looked at: slow steps leave the window still between them."""
        return self.is_known and self._comes_down

    @property
    def pile(self) -> numpy.ndarray | None:
        """Which cells are taken, as last seen."""
        return self._placer.scene.pile if self._placer is not None and self._placer.scene is not None else None

    def note(self, surface: Surface, left: float, line_of: Callable[[Sequence[tuple[int, int]]], str], seconds: float) -> str:
        """What the planner is told of the window as it is now; empty when nothing comes down in it.

        Args:
            surface: The part of the window to look at.
            left: Where the picture begins on the screen.
            line_of: The line for some places, each with its x in the picture and its quarter turns.
            seconds: How long it takes until the first line of a reply runs.
        """
        self.let_go()
        self._plan = None
        is_known = self.is_known
        if not is_known and self._first_looks >= MOST_FIRST_LOOKS:
            return ""

        self._first_looks += not is_known
        placer = self._placer_for(self.hands, surface)
        scene = placer.look_for(LONGEST_LOOK_FOR_A_TURN_IN_SECONDS if is_known else LONGEST_FIRST_LOOK_IN_SECONDS)
        for _ in range(MOST_KEPT_A_TURN):
            if scene is None or not self._lands_before(placer, scene, seconds) or not self._keeps(placer):
                break
            scene = placer.look_for(LONGEST_LOOK_FOR_A_TURN_IN_SECONDS)
        kept, placer.kept, self._comes_down = placer.kept, 0, scene is not None
        self._keep()
        self._plan = plan = plan_for(scene, placer.next_shape, placer.fall.rows_a_second * seconds) if scene else None
        if plan is None:
            return ""

        grid = placer.reader.grid

        def x_of(pixel: float) -> int:
            return round(surface.eyes.place_of((pixel, 0.0))[0] - left)

        lines = [line_of([(x_of(grid.middle_of(fit.column, len(fit.shape[0]))), fit.turns) for fit in pair if fit is not None])
                 for pair in plan.places]

        return words.of(plan, (x_of(grid.left), x_of(grid.left + grid.columns * grid.cell)), lines, kept)

    def _lands_before(self, placer: Placer, scene: Scene, seconds: float) -> bool:
        """Whether what comes down now is too low for a line that runs in this time."""
        return rows_left(scene.pile, scene.piece) < placer.fall.rows_a_second * (seconds + placer.seconds_to_place)

    def _keeps(self, placer: Placer) -> bool:
        """Place what an answer would come too late for, where it leaves the lowest and most level pile.

        Only once a line of the planner placed something in this window: before that nothing says that it is to be moved.
        """
        if self.hands is None:
            return False

        with self.hands.focus_acting():
            has_landed = placer.place_best().outcome is Outcome.LANDED
        placer.kept += has_landed

        return has_landed

    def let_go(self) -> None:
        """Stop keeping: the next line has come, or the request is over."""
        keeper, self._keeper = self._keeper, None
        if keeper is not None:
            keeper.stop()

    def _keep(self) -> None:
        """Go on placing what no line comes in time for, once a line placed something, until the next one comes."""
        if self.hands is not None and self.is_known:
            self._keeper = Keeper(self.hands.focus_acting)
            self._keeper.start(self._placer)

    def take(self, hands: Hands, surface: Surface, places: Sequence[tuple[float, int]]) -> list[Ended]:
        """Place what comes down, one after the other; how each ended.

        Args:
            hands: What sends the keys.
            surface: The part of the window they come down in.
            places: For each, where its middle goes on the screen, and its quarter turns.
        """
        self.let_go()
        placer, plan = self._placer_for(hands, surface), self._plan
        self._plan, self.hands = None, hands
        shapes, is_as_planned = plan.shapes if plan is not None else (), plan is None or placer.is_as_planned(plan)
        ended: list[Ended] = []
        for number, (x, turns) in enumerate(places):
            shape = shapes[number] if number < len(shapes) else None
            place = Place(surface.eyes.pixel_of((x, 0.0))[0], turns, shape)
            ended.append(placer.place(place) if is_as_planned else replace(placer.place_best(), is_instead=True))
            if ended[-1].outcome is not Outcome.LANDED:
                break
        if ended[-1].outcome not in ENDS_KEEPING:
            self._keep()

        return ended

    def _placer_for(self, hands: Hands | None, surface: Surface) -> Placer:
        eyes = surface.eyes
        senses = Senses(eyes.look, hands._press if hands is not None else _sends_nothing, eyes.clock, self.rest,
                        Guard(self.stopped, surface.window.is_still, eyes.clock), eyes.box_of(surface.frame))
        if self._placer is None or self._seen_with != eyes:
            self._placer, self._seen_with = Placer(senses), eyes
        self._placer.senses = senses

        return self._placer


def _sends_nothing(_: str) -> bool:
    return False
