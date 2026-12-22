from __future__ import annotations


class Clock:
    """A clock that only the waits move."""

    def __init__(self) -> None:
        self.now = 100.0
        self.pumped: list[float] = []

    def __call__(self) -> float:
        return self.now

    def pump(self, seconds: float) -> None:
        self.pumped.append(seconds)
        self.now += seconds
