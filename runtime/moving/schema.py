from __future__ import annotations

from dataclasses import dataclass

Point = tuple[float, float]


@dataclass(frozen=True)
class Mover:
    front: Point          # the middle of its edge on the side it goes to, on the screen
    size: Point           # its width and its height, in points
    velocity: Point       # in points a second
    at: float             # when it was there
    goes_in_steps: bool = False

    @property
    def speed(self) -> float:
        """How many points it goes in a second."""
        return (self.velocity[0] ** 2 + self.velocity[1] ** 2) ** 0.5

    @property
    def way(self) -> Point:
        """Which way it goes, of length one."""
        return self.velocity[0] / self.speed, self.velocity[1] / self.speed

    def front_at(self, moment: float) -> Point:
        """Where its front is at another moment, when it goes on as it does."""
        elapsed = moment - self.at

        return self.front[0] + self.velocity[0] * elapsed, self.front[1] + self.velocity[1] * elapsed

    def middle_at(self, moment: float) -> Point:
        """Where its middle is at another moment."""
        (x, y), (across, down), (width, height) = self.front_at(moment), self.way, self.size

        return x - across * width / 2, y - down * height / 2
