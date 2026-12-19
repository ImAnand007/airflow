from dataclasses import dataclass, field
from functools import partial

from runtime.actions import Action
from runtime.snapshot import Element, Snapshot

from .position import NAMES, SQUARES, Move, Position
from .schema import Challenge

IDS = {name: index for index, name in enumerate(NAMES.values(), 1)}


def _notation(move: Move) -> str:
    return "".join(NAMES[square] for square in move)


def _drag(move: str) -> str:
    return f"drag #{IDS[move[:2]]} #{IDS[move[2:]]}"


@dataclass
class Chess:
    white: bool
    replies: tuple[str, ...]
    position: Position = field(default_factory=Position)
    moves: list[str] = field(default_factory=list)
    finished: str = ""

    def __post_init__(self) -> None:
        if not self.white:
            self._reply()

    def snapshot(self) -> Snapshot:
        """Expose all squares, the move history and the actual end of play."""
        squares = [Element(IDS[name], "AXCell", "cell", name + " " + self.position.pieces.get(square, "."))
                   for square, name in NAMES.items()]
        turn = "w" if self.position.white else "b"

        return Snapshot(app={"name": "Chess"}, window="Chess", elements=squares,
                        texts=[self.finished or turn, *self.moves])

    def apply(self, action: Action) -> str:
        """Accept any legal drag and respond with a deterministic legal move."""
        if self.finished:
            return "continued-after-game"
        if action.verb != "drag" or not action.target or not action.target2:
            return "expected-square-drag"
        if max(action.target, action.target2) > len(SQUARES):
            return "unknown-square"

        move = SQUARES[action.target - 1], SQUARES[action.target2 - 1]
        if move not in self.position.legal():
            return "illegal-move"

        self._advance(move)
        if not self.finished:
            self._reply()

        return ""

    def _reply(self) -> None:
        index = len(self.moves) // 2
        expected = self.replies[index] if index < len(self.replies) else ""
        choices = sorted(self.position.legal(), key=_notation)
        selected = next((move for move in choices if _notation(move) == expected), choices[0])
        self._advance(selected)

    def _advance(self, move: Move) -> None:
        self.moves.append(_notation(move))
        self.position = self.position.play(move)
        if next(self.position.legal(), None) is not None:
            return

        if not self.position.in_check(self.position.white):
            self.finished = "½-½"
            return

        self.finished = "0-1" if self.position.white else "1-0"

    def checks(self) -> dict[str, bool]:
        """A completed game can end in a win, a loss or stalemate."""
        return {"played": len(self.moves) >= 2, "opponent-replied": len(self.moves) >= 3,
                "game-over": bool(self.finished)}


def game(language: str, command: str, white: bool) -> Challenge:
    """Provide short checkmates as examples, independently of the legal move judge."""
    if white:
        replies = ("e7e5", "b8c6", "g8f6")
        moves = ("e2e4", "f1c4", "d1h5", "h5f7")
    else:
        replies = ("f2f3", "g2g4")
        moves = ("e7e5", "d8h4")

    reference = tuple(map(_drag, moves)) + ("done",)
    side = "white" if white else "black"

    return Challenge("chess-" + side, "chess", language, command, partial(Chess, white, replies), reference)
