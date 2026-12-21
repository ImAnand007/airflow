from collections.abc import Sequence

FRAME = [0.0, 0.0, 60.0, 60.0]


class LegacyPixels:
    def __init__(self, text: str = "Draw") -> None:
        self.text = text
        self.number = 7
        self.after = 7
        self.grabs = 0
        self.image = object()
        self.frame = FRAME.copy()

    def available(self) -> bool:
        return True

    def window_of(self, pid: int) -> tuple[int, list[float]]:
        return self.number, self.frame

    def grab(self, pid: int) -> tuple[object, list[float]]:
        """Simulate another same-sized window briefly taking focus during PID lookup."""
        self.grabs += 1
        return object(), FRAME

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        return [(self.text, FRAME)] if self.text else []


class Pixels(LegacyPixels):
    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        """Fit a synthetic image to the local observation size."""
        from PIL import Image

        return image.resize(size, Image.Resampling.BOX) if isinstance(image, Image.Image) else None

    def grab_window(self, window_number: int) -> object:
        """Capture only the requested window before focus settles."""
        self.grabs += 1
        self.number = self.after

        return self.image if window_number == 7 else None
