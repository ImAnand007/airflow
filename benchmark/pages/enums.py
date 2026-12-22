from enum import StrEnum


class Kind(StrEnum):
    GAME = "game"
    SOFTWARE = "software"
    REPETITIVE = "repetitive"


class State(StrEnum):
    PLAYING = "playing"
    WON = "won"
    LOST = "lost"
    DRAW = "draw"
    DONE = "done"
