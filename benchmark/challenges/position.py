from collections.abc import Iterator
from dataclasses import dataclass, field

# Two spare files between ranks make diagonal offsets independent of the source square.
WIDTH = 8
STRIDE = WIDTH + 2
SQUARES = tuple(rank * STRIDE + column for rank in range(WIDTH) for column in range(WIDTH))
NAMES = {square: "abcdefgh"[square % STRIDE] + str(square // STRIDE + 1) for square in SQUARES}
START = dict(zip(SQUARES[:16] + SQUARES[-16:], "RNBQKBNRPPPPPPPPpppppppprnbqkbnr", strict=True))
STRAIGHT = (1, -1, STRIDE, -STRIDE)
DIAGONAL = (11, 9, -9, -11)
KNIGHT = (21, 19, 12, 8, -8, -12, -19, -21)
DIRECTIONS = {"R": STRAIGHT, "B": DIAGONAL, "Q": STRAIGHT + DIAGONAL, "K": STRAIGHT + DIAGONAL, "N": KNIGHT}
HOME = frozenset((0, 4, 7, 70, 74, 77))
type Move = tuple[int, int]


@dataclass(frozen=True)
class Position:
    pieces: dict[int, str] = field(default_factory=START.copy)
    white: bool = True
    unmoved: frozenset[int] = HOME
    passing: int | None = None

    def legal(self) -> Iterator[Move]:
        """Generate moves that leave the moving king safe, with automatic queen promotion."""
        for move in self._candidates():
            if not self.play(move).in_check(self.white):
                yield move

    def _candidates(self) -> Iterator[Move]:
        for source, piece in self.pieces.items():
            if piece.isupper() != self.white:
                continue

            destinations = self._pawns(source) if piece.upper() == "P" else self._attacks(source)
            yield from ((source, target) for target in destinations
                        if target not in self.pieces or self.pieces[target].isupper() != self.white)

        yield from self._castles()

    def _attacks(self, source: int) -> Iterator[int]:
        piece = self.pieces[source]
        if piece.upper() == "P":
            forward = STRIDE if piece.isupper() else -STRIDE
            yield from (target for target in (source + forward - 1, source + forward + 1) if target in NAMES)
            return

        for offset in DIRECTIONS[piece.upper()]:
            yield from self._ray(source, offset)

    def _ray(self, source: int, offset: int) -> Iterator[int]:
        target = source + offset
        if self.pieces[source].upper() not in ("K", "N"):
            while target in NAMES and target not in self.pieces:
                yield target
                target += offset

        if target in NAMES:
            yield target

    def _pawns(self, source: int) -> Iterator[int]:
        forward = STRIDE if self.white else -STRIDE
        for target in self._attacks(source):
            if target in self.pieces or target == self.passing:
                yield target

        if source + forward in self.pieces:
            return

        yield source + forward
        if source // STRIDE == (1 if self.white else 6) and source + 2 * forward not in self.pieces:
            yield source + 2 * forward

    def _castles(self) -> Iterator[Move]:
        king = 4 if self.white else 74
        if king not in self.unmoved or self.in_check(self.white):
            return

        for offset, distance in ((1, 3), (-1, 4)):
            if king + offset * distance not in self.unmoved:
                continue
            if any(king + offset * step in self.pieces for step in range(1, distance)):
                continue
            if not self.play((king, king + offset)).in_check(self.white):
                yield king, king + 2 * offset

    def in_check(self, white: bool) -> bool:
        """Find attacks on one king independently of whose turn it is."""
        king = next(square for square, piece in self.pieces.items() if piece == ("K" if white else "k"))

        return any(king in self._attacks(square) for square, piece in self.pieces.items() if piece.isupper() != white)

    def play(self, move: Move) -> "Position":
        """Advance one generated move without changing the previous position."""
        source, target = move
        pieces = self.pieces.copy()
        piece = pieces.pop(source)
        passing = None
        if piece.upper() == "P":
            if target == self.passing:
                del pieces[target - (STRIDE if self.white else -STRIDE)]
            if abs(target - source) == 2 * STRIDE:
                passing = (source + target) // 2
            if target // STRIDE in (0, WIDTH - 1):
                piece = "Q" if self.white else "q"

        if piece.upper() == "K" and abs(target - source) == 2:
            rook = source + (3 if target > source else -4)
            pieces[(source + target) // 2] = pieces.pop(rook)

        pieces[target] = piece

        return Position(pieces, not self.white, self.unmoved.difference(move), passing)
