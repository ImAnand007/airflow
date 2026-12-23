from __future__ import annotations

from dataclasses import dataclass

import numpy

LEAST_SHARE_OF_A_COLOR = 0.22        # how far from gray, as a share of its strongest level
LIGHTEST_BLACK, DARKEST_WHITE = 60.0, 215.0


@dataclass(frozen=True)
class Tone:
    first: float                     # degrees of the color wheel, where red is 0, green 120 and blue 240
    last: float

    def covers(self, degrees: numpy.ndarray) -> numpy.ndarray:
        """Where a color wheel shows this tone."""
        return (degrees - self.first) % 360 <= (self.last - self.first) % 360


# The words a line may name a color with, as a person tells them apart.
TONES = {"red": Tone(340, 18), "orange": Tone(18, 45), "yellow": Tone(43, 70), "green": Tone(68, 180),
         "blue": Tone(166, 262), "purple": Tone(255, 312), "pink": Tone(300, 350)}

def share_of(name: str, colors: numpy.ndarray) -> float:
    """How much of a picture is of a color, from 0 to 1."""
    levels = colors.reshape(-1, 3).astype(numpy.float32)
    strongest, spread = levels.max(axis=1), levels.max(axis=1) - levels.min(axis=1)
    is_dark = strongest < LIGHTEST_BLACK
    is_gray = spread < LEAST_SHARE_OF_A_COLOR * strongest
    if name in TONES:
        is_named = ~is_dark & ~is_gray & TONES[name].covers(_degrees(levels))
    else:
        is_light = strongest >= DARKEST_WHITE
        is_named = {"black": is_dark, "white": is_gray & is_light, "gray": is_gray & ~is_light & ~is_dark}[name]

    return float(is_named.mean()) if len(levels) else 0.0


def _degrees(levels: numpy.ndarray) -> numpy.ndarray:
    """Where each color is on the color wheel."""
    red, green, blue = levels.T
    spread = numpy.maximum(levels.max(axis=1) - levels.min(axis=1), 1.0)
    of_red, of_green = (green - blue) / spread % 6, (blue - red) / spread + 2
    strongest = levels.argmax(axis=1)

    return 60.0 * numpy.choose(strongest, (of_red, of_green, (red - green) / spread + 4))
