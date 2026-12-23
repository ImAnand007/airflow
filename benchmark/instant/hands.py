from __future__ import annotations

import os
import time
from collections.abc import Iterable, Iterator
from urllib.parse import unquote_plus

from benchmark.instant.scenes import Reader, Screen, app_path
from runtime.actions import Action, parse_line
from runtime.executor import SHORTCUTS
from runtime.result import DONE, Result
from runtime.safety import StopFlag
from runtime.session import Report
from runtime.snapshot import Snapshot


ENOUGH_LINES = 8               # "keep going down" goes on until the person stops it


def readable(line: str) -> str:
    """One line in the form two lines that do the same share."""
    plain = unquote_plus(line) if line.startswith("open_url ") else line

    return SHORTCUTS.get(plain, plain).removeprefix("key ").replace(os.path.expanduser("~"), "~")


def named(action: Action, snapshot: Snapshot | None) -> str:
    """The line of an action, with the name of its control instead of its number."""
    element = snapshot.get(action.target) if snapshot is not None and action.target is not None else None
    if element is None:
        return action.line()

    return f'{action.verb} "{element.label}"'


class Hands:
    dry_run = False

    def __init__(self, screen: Screen) -> None:
        self.stop, self.browser, self.last_opened, self.review = StopFlag(), None, None, None
        self._screen = screen
        self.ran: list[tuple[str, float]] = []

    def run(self, action: Action, snapshot: Snapshot | None, language: str, wait: bool = True) -> Result:
        """Note the line and its moment, and show the page an address opens."""
        self.ran.append((named(action, snapshot), time.perf_counter()))
        if len(self.ran) >= ENOUGH_LINES:
            self.stop.set()
        if action.verb == "open_app":
            self.last_opened = app_path(action.text or "")
        if action.verb == "open_url":
            self._screen.visit(action.text or "")

        return Result(DONE, action.line())

    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        """Every made-up app is there at once."""
        return True


class Reads:
    def prime(self, snapshot: Snapshot | None) -> None:
        """The local selector has the window read when speech begins; nothing is worked out ahead here."""

    def plan(self, language: str, transcript: str, snapshot: Snapshot | None, history: list[str]) -> Iterator[Action]:
        """A model that never has a line of its own."""
        return iter(())


class Asked:
    def __init__(self, who: str, reader: Reader, asked: list[str]) -> None:
        self.reader, self.brain = reader, Reads()
        self._who, self._asked = who, asked

    def handle(self, transcript: str, language: str, *arguments: object, look: bool = False,
               forbid: Iterable[str] = (), **options: object) -> Report:
        """Note that a model was asked; only the planner says it is done."""
        self._asked.append(self._who)

        return Report(lang=language, transcript=transcript, finished=self._who == "planner")


def same(line: str, wanted: Iterable[str]) -> bool:
    """Whether a line that ran is one of the lines a step allows."""
    ran = readable(line)

    return any(ran == readable(option) for option in wanted)


def is_action(line: str) -> bool:
    """Whether a line touches the Mac: an answer and a note do not."""
    action = parse_line(line) if not line.startswith(("press ", "open ", "menu ")) else None

    return action is None or action.verb not in ("answer", "note", "erase")
