from __future__ import annotations

import pytest

from runtime import liveapps


class Accessibility:
    """An app whose window answers from the given poll on."""

    def __init__(self, reader: Reader, shown_at: int) -> None:
        self.reader, self.shown_at = reader, shown_at

    def app_element(self, pid: int) -> str:
        return f"app {pid}"

    def attr_raw(self, element: str, name: str) -> str | None:
        return f"{name} of {element}" if self.reader.pumped >= self.shown_at else None


class Reader:
    def __init__(self, shown_at: int, front: dict | None) -> None:
        self.pumped, self.shown = 0, front
        self.ax = Accessibility(self, shown_at)

    def pump(self, seconds: float) -> None:
        self.pumped += 1

    def front(self) -> dict | None:
        return self.shown


@pytest.mark.parametrize(("shown_at", "front", "polls"), [
    (1, {"pid": 7}, 1), (3, {"pid": 7}, 3), (99, {"pid": 7}, liveapps.WINDOW_POLLS), (1, None, liveapps.WINDOW_POLLS)])
def test_an_app_is_waited_for_only_until_its_window_answers(shown_at: int, front: dict | None, polls: int) -> None:
    reader = Reader(shown_at, front)

    liveapps.await_window(reader)

    assert reader.pumped == polls
