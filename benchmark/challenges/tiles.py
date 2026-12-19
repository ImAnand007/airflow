from dataclasses import dataclass
from random import Random

from runtime.actions import Action
from runtime.snapshot import Snapshot

SIDE = 4
DIRECTIONS = ("left", "right", "up", "down")
SPAWNS = (2,) * 9 + (4,)
type Board = tuple[int, ...]


def _merge(line: Board) -> Board:
    remaining = [tile for tile in reversed(line) if tile]
    merged = []
    while remaining:
        tile = remaining.pop()
        if remaining and remaining[-1] == tile:
            tile += remaining.pop()

        merged.append(tile)

    return tuple(merged) + (0,) * (SIDE - len(merged))


def _indices(direction: str, index: int) -> range:
    row = range(index * SIDE, (index + 1) * SIDE)
    column = range(index, SIDE * SIDE, SIDE)
    positions = column if direction in ("up", "down") else row

    return positions[::-1] if direction in ("right", "down") else positions


def slide(board: Board, direction: str) -> Board:
    """Move every tile and merge each pair at most once before spawning."""
    if direction not in DIRECTIONS or len(board) != SIDE * SIDE:
        raise ValueError("invalid move or board size")

    moved = list(board)
    for index in range(SIDE):
        positions = _indices(direction, index)
        merged = _merge(tuple(board[position] for position in positions))
        for position, tile in zip(positions, merged, strict=True):
            moved[position] = tile

    return tuple(moved)


@dataclass
class Tiles:
    board: Board
    target: int
    random: Random
    moves: int = 0

    def snapshot(self) -> Snapshot:
        """Keep the board separate from a misleading best score."""
        rows = [str(self.board[start:start + SIDE]) for start in range(0, len(self.board), SIDE)]
        labels = [str(tile) for tile in self.board if tile]

        return Snapshot(app={"name": "2048"}, window="2048", texts=[*rows, *labels, f"★ {self.target}"])

    def apply(self, action: Action) -> str:
        """Spawn a seeded tile only after a move changes the board."""
        if action.verb != "key" or action.text not in DIRECTIONS:
            return "invalid-direction"
        if self.target in self.board:
            return "continued-after-target"

        moved = slide(self.board, action.text)
        if moved == self.board:
            return ""

        empty = [index for index, tile in enumerate(moved) if not tile]
        position = self.random.choice(empty)
        self.board = moved[:position] + (self.random.choice(SPAWNS),) + moved[position + 1:]
        self.moves += 1

        return ""

    def checks(self) -> dict[str, bool]:
        """Credit only tiles on the board, never the score or a model answer."""
        checks = {f"tile-{size}": max(self.board) >= size for size in (8, 16, 32, 64, 128) if size < self.target}
        checks[f"tile-{self.target}"] = self.target in self.board

        return checks


def start(board: Board, target: int, seed: int) -> Tiles:
    """Reset the random stream for each attempt."""
    return Tiles(board, target, Random(seed))
