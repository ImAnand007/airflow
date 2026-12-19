from functools import partial

from .chess import game
from .schema import Challenge
from .tiles import DIRECTIONS, start

INITIAL = (2, 2) + (0,) * 14
NEAR = (32, 32, 64) + (0,) * 13
REACHED = (64, 2) + (0,) * 14
PATHS = {
    "full": (INITIAL, 256, 2,
             "lulluuuruluuuuuuluuuuruuruluuuuuuuurrurururuuuurulluuruluurullllllrlurullrlulrllluluuruuururrllr"
             "urruuuruluuuruuurruluululuuuululurulll"),
    "repeat": (INITIAL, 256, 0,
               "luurlluulluluuuuuuuruuuluurullluulurulluuruuruuuruuruuluruuruuuullullrluruluuluurluulluuluulurur"
               "uluurulrurulurruruuuruuulurruuurululuuuuuururulurruuluururulul"),
    "endgame": (NEAR, 128, 0, "ll"),
    "reached": (REACHED, 64, 0, ""),
}
KEYS = {direction[0]: "key " + direction for direction in DIRECTIONS}


def _reference(moves: str) -> tuple[str, ...]:
    if not moves:
        return ("done",)

    turns = [KEYS[letter] for letter in moves]
    turns[0] = "long\n" + turns[0]

    return (*turns, "done")


def games(language: str, commands: dict[str, str]) -> list[Challenge]:
    """Exercise two full seeded runs, a merge chain and an already reached goal."""
    challenges = [game(language, commands["white"], True), game(language, commands["black"], False)]
    for name, (board, target, seed, moves) in PATHS.items():
        challenges.append(Challenge("tiles-" + name, "tiles", language, commands[name],
                                    partial(start, board, target, seed), _reference(moves)))

    return challenges
