from collections.abc import Callable

from runtime.axtree import Snapshot
from runtime.picturebudget import PictureContext
from runtime.picturescreen import Captured


class FakePixels:
    def __init__(
        self,
        fitted: object | None = None,
        points: object | None = None,
        fitted_error: Exception | None = None,
        points_error: Exception | None = None,
        on_convert: Callable[[], None] | None = None,
    ) -> None:
        self.fitted = fitted
        self.points = points
        self.fitted_error = fitted_error
        self.points_error = points_error
        self.on_convert = on_convert
        self.fitted_calls: list[tuple[object, list[float], tuple[int, int]]] = []
        self.points_calls: list[tuple[object, list[float], tuple[int, int]]] = []

    def pointer_fitted_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        self.fitted_calls.append((image, frame, size))
        if self.fitted_error is not None:
            raise self.fitted_error
        if self.on_convert is not None:
            self.on_convert()

        return self.fitted

    def pointer_picture(self, image: object, frame: list[float], size: tuple[int, int]) -> object | None:
        self.points_calls.append((image, frame, size))
        if self.points_error is not None:
            raise self.points_error
        if self.on_convert is not None:
            self.on_convert()

        return self.points


class FakeScreen:
    def __init__(
        self,
        captured_result: Captured | None = None,
        enabled: bool = True,
        snapshot: Snapshot | None = None,
        error: Exception | None = None,
        safe_text: bool = True,
    ) -> None:
        self.captured_result = captured_result
        self.enabled = enabled
        self.snapshot = snapshot
        self.error = error
        self.safe_text = safe_text
        self.enabled_checks = 0
        self.capture_calls: list[PictureContext] = []
        self.read_calls = 0
        self.identity_checks = 0
        self.safe_text_calls: list[Captured] = []

    def is_enabled(self) -> bool:
        self.enabled_checks += 1

        return self.enabled

    def is_safe_text(self, captured: Captured) -> bool:
        self.safe_text_calls.append(captured)

        return self.safe_text

    def capture(self, context: PictureContext) -> Captured | None:
        self.capture_calls.append(context)
        if self.error is not None:
            raise self.error

        return self.captured_result

    def read(self) -> Snapshot | None:
        self.read_calls += 1

        return self.snapshot

    def identity_holds(self, context: PictureContext) -> bool:
        self.identity_checks += 1

        return self.snapshot is not None
