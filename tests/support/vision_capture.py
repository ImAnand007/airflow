from collections.abc import Callable, Sequence

from runtime import look
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.picturebudget import PictureBudget
from runtime.picturescreen import PictureScreen

WINDOW = [0.0, 0.0, 1512.0, 982.0]
WINDOW_NUMBER = 42
BOARD = Binding("board", (0,), "page", "https://board.example.org/")


class PictureReader:
    AS = None

    def __init__(self, snapshot: Snapshot) -> None:
        assert snapshot.binding is not None
        self.binding = snapshot.binding
        self.snapshot = snapshot
        self.ax = self

    def front(self) -> dict[str, object]:
        """Return the selected application."""
        return dict(self.snapshot.app)

    def actual_front(self) -> dict[str, object]:
        """Report the foreground application on each live check."""
        return self.front()

    def app_element(self, pid: int) -> int:
        """Resolve the synthetic application handle."""
        assert pid == self.snapshot.app["pid"]
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        """Expose the focused window and the path to its active tab."""
        if handle == self.snapshot.app["pid"] and name == "AXFocusedWindow":
            return self.binding.window
        if handle == self.binding.window and name == "AXChildren" and self.binding.page:
            return [self.binding.page]

        return None

    def attr(self, handle: object, name: str) -> object:
        """Resolve the native window number or active page address."""
        if handle == self.binding.window and name == "AXWindowNumber":
            return WINDOW_NUMBER
        if handle == self.binding.page and name == "AXURL":
            return self.binding.url

        return None

    def attrs(self, handle: object, names: Sequence[str]) -> dict[str, object]:
        """Expose the active document and revalidate live control roles."""
        if handle == self.binding.window:
            return {"AXRole": "AXWindow", "AXChildren": self.attr_raw(handle, "AXChildren")}
        if self.binding.page and handle == self.binding.page:
            return {"AXRole": "AXWebArea", "AXURL": self.binding.url}

        control = next((element for element in self.snapshot.elements if element.handle == handle), None)
        return {"AXRole": control.role} if control else {}

    def window(self, pid: int, limits: object) -> tuple[dict[str, object], dict[str, object]]:
        """Rebuild a fresh tree without any synthetic picture elements."""
        assert pid == self.snapshot.app["pid"]
        children: list[dict[str, object]] = [
            {"role": element.role, "_ax": element.handle, "frame": element.frame, "in_web": element.in_web,
             "title": "" if element.kind == "canvas" else element.label,
             "value": element.value, "focused": element.focused}
            for element in self.snapshot.elements if not element.seen
        ]
        if self.binding.page:
            children = [{"role": "AXWebArea", "_ax": self.binding.page, "url": self.binding.url, "children": children}]

        tree = {"role": "AXWindow", "_ax": self.binding.window, "children": children}
        return {"title": self.snapshot.window, "tree": tree}, {}

    def menu_tree(self, pid: int, limits: object) -> tuple[None, dict[str, object]]:
        """Keep the synthetic menu bar empty."""
        return None, {}

    def pump(self, seconds: float) -> None:
        """Settle immediately without a platform event loop."""
        assert seconds >= 0


class WindowPixels:
    def __init__(self, pid: int, image: object, frame: list[float]) -> None:
        self.pid = pid
        self.image = image
        self.frame = frame
        self.grabs = 0
        self.reads = 0
        self.levels: list[str] = []

    def available(self) -> bool:
        """Allow synthetic capture."""
        return True

    def window_of(self, pid: int) -> tuple[int, list[float]] | None:
        """Locate the process's sole native window."""
        return (WINDOW_NUMBER, self.frame.copy()) if pid == self.pid else None

    def grab(self, pid: int) -> tuple[object, None]:
        """Reject capture by process alone."""
        raise AssertionError("An exact window number is required")

    def grab_window(self, window_number: int) -> object:
        """Return only the requested native window image."""
        assert window_number == WINDOW_NUMBER
        self.grabs += 1
        return self.image

    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        """Fit a synthetic image to the local observation size."""
        from PIL import Image

        return image.resize(size, Image.Resampling.BOX) if isinstance(image, Image.Image) else None

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> list[tuple[str, list[float]]]:
        """Report readable text from the exact capture."""
        assert image is self.image
        self.reads += 1
        self.levels.append(level)
        return [("Draw", [0.1, 0.1, 0.2, 0.1])]


def picture_request(reader: PictureReader, pixels: WindowPixels, consent: Callable[[], bool]) -> look.PictureRequest:
    """Use the same guarded screen for every turn of one request."""
    return look.PictureRequest(PictureScreen(reader, consent, lambda: pixels), PictureBudget())


def render(snapshot: Snapshot, pixels: WindowPixels) -> look.Picture:
    """Require an authorized picture from the injected window."""
    request = picture_request(PictureReader(snapshot), pixels, lambda: True)
    picture = request.take(snapshot)

    assert picture is not None
    assert request.ok_to_send(snapshot, picture)
    assert pixels.grabs == 1
    assert pixels.levels == ["accurate", "fast"]
    return picture
