from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy

from .enums import Outcome
from .fits import Fit, fits_of_two
from .limits import (LAGS_TO_PLACE, LONGEST_BETWEEN_TWO_IN_SECONDS, MOST_PLACES_TRIED, PAUSE_WHEN_KEEPING_IN_SECONDS,
                     ROWS_TO_BEGIN, SECONDS_TO_PLACE)
from .pile import lands_at
from .placer import Placer
from .plan import Plan, rows_left
from .schema import Ended, Place, Scene

ENDS_KEEPING = frozenset({Outcome.STOPPED, Outcome.LOST, Outcome.UNSEEN, Outcome.DEAF})


@dataclass
class StandIn:
    """Places what no line of the planner can come in time for, where it leaves the lowest and most level pile."""

    placer: Placer
    line_at: float = field(default=0.0, init=False)          # when the next line is expected to run
    placed: int = field(default=0, init=False)               # since the last note

    def is_as_planned(self, plan: Plan) -> bool:
        """Whether what comes down now does it onto the pile that a line was planned on."""
        scene = self.placer.look_for(LONGEST_BETWEEN_TWO_IN_SECONDS)

        return scene is None or numpy.array_equal(scene.pile, plan.pile)

    def has_to_place(self, scene: Scene) -> bool:
        """Whether what comes down now will be too low by the time the next line can run."""
        seconds = max(0.0, self.line_at - self.placer.senses.clock()) + SECONDS_TO_PLACE + LAGS_TO_PLACE * self.placer.lag

        return rows_left(scene.pile, scene.piece) <= self.placer.fall.rows_a_second * seconds

    def place(self) -> Ended:
        """Bring what comes down now to its best place, with the one after it in mind."""
        scene = self.placer.look_for(LONGEST_BETWEEN_TWO_IN_SECONDS)
        if scene is None:
            return Ended(Outcome.NOTHING)

        best = self._best(scene)
        if best is None:
            return Ended(Outcome.BLOCKED)

        middle = self.placer.reader.grid.middle_of(best.column, len(best.shape[0]))
        ended = self.placer.place(Place(middle, best.turns, scene.piece.shape))
        self.placed += ended.outcome is Outcome.LANDED

        return ended

    def keep(self, seconds: float, is_over: Callable[[], bool]) -> None:
        """For some time, place each thing that the next line would come too late for."""
        senses = self.placer.senses
        until = senses.clock() + seconds
        while not is_over() and senses.clock() < until:
            scene = self.placer.look_for(PAUSE_WHEN_KEEPING_IN_SECONDS)
            if scene is not None and self.has_to_place(scene):
                is_over_now = self.place().outcome in ENDS_KEEPING or not self.placer.has_answered
                if is_over_now:
                    return
            senses.rest(PAUSE_WHEN_KEEPING_IN_SECONDS)

    def _best(self, scene: Scene) -> Fit | None:
        piece, following = scene.piece, self.placer.next_shape
        lands = lands_at(scene.pile, piece.shape, piece.column, int(piece.row))
        if lands is None:
            return None

        row = min(int(piece.row) + ROWS_TO_BEGIN, lands)
        after = (following, (scene.pile.shape[1] - len(following[0])) // 2, 0) if following else None
        pairs = fits_of_two(scene.pile, (piece.shape, piece.column, row), after, MOST_PLACES_TRIED)
        places = [first for first, _ in pairs or fits_of_two(scene.pile, (piece.shape, piece.column, row), None, 1)]
        if not self.placer.has_answered:           # a key has to be seen to move it before one lets it go
            places = [fit for fit in places if fit.turns or fit.column != piece.column]

        return next(iter(places), None)
