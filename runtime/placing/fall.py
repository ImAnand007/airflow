from __future__ import annotations

from dataclasses import dataclass, field

from .limits import FIRST_ROWS_A_SECOND, LEAST_ROWS_TIMED, SHARE_OF_A_NEW_SPEED
from .schema import Scene, Shape


@dataclass
class Fall:
    """Times how fast things come down by themselves."""

    rows_a_second: float = field(default=FIRST_ROWS_A_SECOND, init=False)
    _since: tuple[float, float] | None = field(default=None, init=False)     # when, and at which row, it was first seen
    _last: tuple[Shape, float] | None = field(default=None, init=False)
    _is_timed: bool = field(default=False, init=False)

    def saw(self, scene: Scene) -> None:
        """Take in where it is now; a key that moves it starts over, as it may come down with it."""
        piece = scene.piece
        if piece is None:
            return
        if self._since is None or self._last is None or self._last[0] != piece.shape or piece.row < self._last[1]:
            self.begin()
            self._since = scene.at, piece.row

        self._last = piece.shape, piece.row
        rows, seconds = piece.row - self._since[1], scene.at - self._since[0]
        if rows >= LEAST_ROWS_TIMED:
            share = SHARE_OF_A_NEW_SPEED if self._is_timed else 1.0
            self.rows_a_second += share * (rows / seconds - self.rows_a_second)
            self._is_timed, self._since = True, (scene.at, piece.row)

    def begin(self) -> None:
        """Forget the last one: it was let go, or a key brings it down."""
        self._since = self._last = None
