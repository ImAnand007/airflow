from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy

from ..steering.enums import Outcome as Halt
from ..steering.field import Box
from ..steering.schema import Look
from .ahead import Ahead
from .enums import Outcome
from .fall import Fall
from .fits import fits
from .limits import (DOWN, FIRST_LAG_IN_SECONDS, LAGS_OF_AN_ANSWER, LAGS_TO_PLACE, LEAST_ANSWER_IN_SECONDS, LEFT, LET_GO,
                     LONGEST_BETWEEN_TWO_IN_SECONDS, LONGEST_FIND_IN_SECONDS, LONGEST_HIDDEN_IN_SECONDS,
                     LONGEST_LANDING_IN_SECONDS, MOST_LOOKS_MISSED, MOST_ROWS_HIDDEN,
                     MOST_LOOKS_UNLIKE, MOST_TRIES, MOST_TRIES_WITH_NO_ANSWER, PAUSE_BETWEEN_FIRST_LOOKS_IN_SECONDS,
                     PAUSE_BETWEEN_LOOKS_IN_SECONDS, PAUSE_WHEN_KEEPING_IN_SECONDS, RIGHT, SECONDS_TO_PLACE, SHARE_OF_A_NEW_LAG, TURN)
from .pile import lands_at, with_shape, without_full_rows
from .plan import Plan, rows_left
from .reader import Reader
from .schema import Ended, Piece, Place, Scene, Shape, turned, turns_between

HALTS = {Halt.STOPPED: Outcome.STOPPED, Halt.LOST: Outcome.LOST, Halt.UNSEEN: Outcome.UNSEEN}
MOST_STEPS_DOWN_AT_ONCE = 3
ENDS_KEEPING = frozenset({Outcome.STOPPED, Outcome.LOST, Outcome.UNSEEN, Outcome.DEAF, Outcome.NOTHING})


class Halted(Exception):
    def __init__(self, outcome: Outcome) -> None:
        super().__init__(outcome.name)
        self.outcome = outcome


@dataclass(frozen=True)
class Senses:
    look: Callable[[], Look | None]
    press: Callable[[str], bool]
    clock: Callable[[], float]
    rest: Callable[[float], None]
    halted: Callable[[], Halt | None]        # why it has to end now, when it has to
    bounds: Box                              # where things may come down, in pixels of a look


@dataclass
class Placer:
    """Turns what comes down, brings it over a place and lets it go, each step seen before the next one."""

    senses: Senses
    reader: Reader = field(default_factory=Reader)
    lag: float = field(default=FIRST_LAG_IN_SECONDS, init=False)
    turns_right: bool = field(default=True, init=False)      # which way the key turns it
    lets_go: bool = field(default=True, init=False)          # whether the key for it lets it go
    has_answered: bool = field(default=False, init=False)
    scene: Scene | None = field(default=None, init=False)    # the last one that was read
    kept: int = field(default=0, init=False)                 # placed with no line for them, since the last note
    fall: Fall = field(default_factory=Fall, init=False)
    ahead: Ahead = field(default_factory=Ahead, init=False)  # what comes after it, where the window shows it
    next_shape: Shape | None = field(default=None, init=False)
    _before: Look | None = field(default=None, init=False)   # the last look before what comes down now came
    _seen: Look | None = field(default=None, init=False)
    _missed: int = field(default=0, init=False)

    def place(self, place: Place) -> Ended:
        """Bring what comes down now, or next, to one place."""
        try:
            return self._place(place)
        except Halted as halted:
            return Ended(halted.outcome)

    def place_best(self) -> Ended:
        """Bring what comes down now to where it leaves the lowest and most level pile."""
        piece = self.scene.piece if self.scene is not None else None
        best = next(iter(fits(self.scene.pile, piece.shape, piece.column, int(piece.row) + 1)), None) if piece else None
        if best is None:
            return Ended(Outcome.BLOCKED)

        return self.place(Place(self.reader.grid.middle_of(best.column, len(best.shape[0])), best.turns, piece.shape))

    def look_for(self, seconds: float) -> Scene | None:
        """What the window shows, looked at for this long at most: with something coming down when anything does."""
        try:
            return self._next_piece(seconds)
        except Halted:
            return None

    def is_as_planned(self, plan: Plan) -> bool:
        """Whether what comes down now does it onto the pile that a line was planned on."""
        scene = self.look_for(LONGEST_BETWEEN_TWO_IN_SECONDS)

        return scene is None or numpy.array_equal(scene.pile, plan.pile)

    def keep(self, seconds: float, is_over: Callable[[], bool]) -> None:
        """For some time, place what would come down where it is by itself, each at the last moment."""
        until = self.senses.clock() + seconds
        while not is_over() and self.senses.clock() < until:
            scene = self.look_for(PAUSE_WHEN_KEEPING_IN_SECONDS)
            if scene is not None and rows_left(scene.pile, scene.piece) <= self.fall.rows_a_second * self.seconds_to_place:
                ended = self.place_best().outcome
                self.kept += ended is Outcome.LANDED
                if ended in ENDS_KEEPING:
                    return
            self.senses.rest(PAUSE_WHEN_KEEPING_IN_SECONDS)

    @property
    def seconds_to_place(self) -> float:
        """How long it takes at most to bring something to its place, with one try more than needed."""
        return SECONDS_TO_PLACE + LAGS_TO_PLACE * self.lag

    def _place(self, place: Place) -> Ended:
        scene = self._next_piece(LONGEST_BETWEEN_TWO_IN_SECONDS if self.reader.is_known else LONGEST_FIND_IN_SECONDS)
        if scene is None:
            return Ended(Outcome.NOTHING)

        shape = turned(place.shape or scene.piece.shape, place.turns)
        if turns_between(scene.piece.shape, shape) is None:
            return Ended(Outcome.OTHER)

        column = self.reader.grid.column_at(place.x, len(shape[0]))
        unmoved = 0
        for _ in range(MOST_TRIES):
            before = scene.piece
            scene = self._brought(self._as_turned(scene, shape), column, shape)
            if scene.piece is None:
                return Ended(Outcome.ELSEWHERE)
            if (scene.piece.shape, scene.piece.column) == (shape, column):
                return self._let_go(scene)
            unmoved = unmoved + 1 if (before.shape, before.column) == (scene.piece.shape, scene.piece.column) else 0
            if unmoved >= MOST_TRIES_WITH_NO_ANSWER:
                break

        return Ended(Outcome.BLOCKED if self.has_answered else Outcome.DEAF)

    def _as_turned(self, scene: Scene, shape: Shape) -> Scene:
        """Turn it until it looks as asked, with as many keys at once as it takes."""
        before = scene.piece.shape
        times = turns_between(before, shape)
        if not times:
            return scene

        presses = times if self.turns_right or turns_between(shape, before) == times else 4 - times
        scene = self._sent(TURN, presses, lambda piece: piece.shape == shape)
        if scene.piece is not None and scene.piece.shape not in (before, shape):
            is_other_way = turned(before, -presses) == scene.piece.shape and self.turns_right
            self.turns_right = self.turns_right and not is_other_way

        return scene

    def _brought(self, scene: Scene, column: int, shape: Shape) -> Scene:
        """Bring it over a column, with as many keys at once as it takes."""
        if scene.piece is None or scene.piece.shape != shape or scene.piece.column == column:
            return scene

        aside = column - scene.piece.column

        return self._sent(RIGHT if aside > 0 else LEFT, abs(aside), lambda piece: piece.column == column)

    def _sent(self, key: str, times: int, is_there: Callable[[Piece], bool]) -> Scene:
        """Send a key some times and look until it did what it was sent for, or nothing more comes of it."""
        first = last = self.scene.piece
        for _ in range(times):
            self._press(key)
        changed_at = sent_at = self.senses.clock()
        while True:
            scene = self._look()
            piece = scene.piece if scene is not None else None
            now = self.senses.clock()
            if piece is not None and is_there(piece) and not piece.is_between:
                self._learn(sent_at, now)
                return scene
            if piece is not None and (piece.shape, piece.column) != (last.shape, last.column):
                self.has_answered = True
                changed_at, last = now, piece
            answer = max(LEAST_ANSWER_IN_SECONDS, LAGS_OF_AN_ANSWER * self.lag) + (self.lag if last is first else 0.0)
            hidden = max(LONGEST_HIDDEN_IN_SECONDS, MOST_ROWS_HIDDEN / self.fall.rows_a_second)
            if now - changed_at > (answer if piece is not None else hidden):
                return self.scene
            self.senses.rest(PAUSE_BETWEEN_LOOKS_IN_SECONDS)

    def _learn(self, sent_at: float, now: float) -> None:
        self.has_answered = True
        self.lag += SHARE_OF_A_NEW_LAG * (now - sent_at - self.lag)

    def _let_go(self, scene: Scene) -> Ended:
        """Let it go and see it land, with steps down where the key does not let go."""
        pile, piece = scene.pile, scene.piece
        row = lands_at(pile, piece.shape, piece.column, int(piece.row))
        if row is None:
            return Ended(Outcome.ELSEWHERE)

        landed = with_shape(pile, piece.shape, piece.column, row)
        after, rows_gone = without_full_rows(landed)
        self.reader.piles = [pile, landed, after]
        self._before = self._seen
        self.fall.begin()
        if self.lets_go:
            self._press(LET_GO)
        rows = row - int(piece.row)
        until = self.senses.clock() + (LONGEST_LANDING_IN_SECONDS if self.lets_go else self._longest_way_down(rows))
        while not self._has_landed(pile, landed):
            if self.senses.clock() >= until:
                if not self.lets_go:
                    return Ended(Outcome.ELSEWHERE)
                self.lets_go, until = False, self.senses.clock() + self._longest_way_down(rows)
            if not self.lets_go:
                self._step_down()
            self.senses.rest(PAUSE_BETWEEN_LOOKS_IN_SECONDS)
        self.reader.piles = [landed, after]
        self.scene = Scene(self.scene.at, after, self.scene.piece)

        return Ended(Outcome.LANDED, rows_gone)

    def _longest_way_down(self, rows: int) -> float:
        return LONGEST_LANDING_IN_SECONDS + rows * (self.lag + LEAST_ANSWER_IN_SECONDS) / MOST_STEPS_DOWN_AT_ONCE

    def _step_down(self) -> None:
        for _ in range(MOST_STEPS_DOWN_AT_ONCE):
            self._press(DOWN)
        self.senses.rest(self.lag)

    def _has_landed(self, pile: numpy.ndarray, landed: numpy.ndarray) -> bool:
        """Whether the pile took it in: its cells are taken with it no longer over them, or its rows are gone."""
        scene = self._look()
        if scene is None:
            return False

        drawn = scene.pile if scene.piece is None else with_shape(scene.pile, scene.piece.shape, scene.piece.column,
                                                                  round(scene.piece.row))

        return bool((landed & ~drawn).sum() == 0 or (pile & ~drawn).any())

    def _next_piece(self, seconds: float) -> Scene | None:
        """Look until something comes down; None when nothing does in this time."""
        until, self.reader.unlike = self.senses.clock() + seconds, 0
        while self.senses.clock() < until and self.reader.unlike < MOST_LOOKS_UNLIKE:
            scene = self._look()
            if scene is not None and scene.piece is not None and not scene.piece.is_between:
                self.reader.piles = [scene.pile]
                self._look_ahead(scene.piece)
                return scene
            self.senses.rest(PAUSE_BETWEEN_LOOKS_IN_SECONDS if self.reader.is_known else PAUSE_BETWEEN_FIRST_LOOKS_IN_SECONDS)

        return None

    def _look_ahead(self, piece: Piece) -> None:
        """Read what comes next, once it is known where that is shown: where this one was before it came."""
        before, self._before = self._before, None
        if before is not None and not self.ahead.is_found:
            self.ahead.learn(before, piece.shape, self.reader.tint, self.reader.grid)
        self.next_shape = self.ahead.read(self._seen, self.reader.cells)

    def _look(self) -> Scene | None:
        self._stop_when_halted()
        look = self.senses.look()
        if look is None:
            self._missed += 1
            if self._missed >= MOST_LOOKS_MISSED:
                raise Halted(Outcome.UNSEEN)
            return None

        self._missed, self._seen = 0, look
        scene = self.reader.read(look) if self.reader.is_known else self.reader.find(look, self.senses.bounds)
        if scene is not None:
            self.scene = scene
            self.fall.saw(scene)

        return scene

    def _press(self, key: str) -> None:
        self._stop_when_halted()
        if not self.senses.press(key):
            raise Halted(Outcome.STOPPED)

    def _stop_when_halted(self) -> None:
        halted = self.senses.halted()
        if halted is not None:
            raise Halted(HALTS.get(halted, Outcome.LOST))
