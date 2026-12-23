from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import host
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, STOPPED, Executor, Result
from runtime.files.undoing import RECENT_IN_SECONDS, FileUndo
from tests.files.disk import FakeTrash
from tests.files.test_running import NoReader


class KeyExecutor(Executor):
    """Says which keys would have gone to the app in front instead of sending them."""

    def __init__(self) -> None:
        super().__init__(NoReader(), "direct")
        self.vault, self.sent = object(), []

    def _do_key(self, action, element, snapshot, risk) -> Result:
        self.sent.append(action.text)

        return Result(DONE, action.line())

    def says(self, line: str) -> Result:
        """Run one line."""
        return self.run(parse_line(line), None, "en")

    def begins_another_command(self) -> None:
        """What the live loop does when the person says something else."""
        self.vault = object()


@pytest.fixture(autouse=True)
def this_disk(disk: FakeTrash) -> Iterator[None]:
    host.set_host(SimpleNamespace(files=disk, guards=SimpleNamespace(secure_input_active=lambda: False)))
    yield
    host.set_host(None)


def test_an_undo_takes_back_all_that_the_last_command_did_with_files(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('make_folder "~/Trips"')
    executor.says('move_file "~/Downloads/scan.pdf" "~/Trips"')
    executor.says('rename "~/Trips/scan.pdf" "Ticket"')
    executor.begins_another_command()

    result = executor.says("key cmd+z")

    assert result.status == DONE and "undone" in result.detail
    assert (home / "Downloads" / "scan.pdf").read_text() == "a scan" and not (home / "Trips").exists()
    assert executor.sent == []


def test_only_the_last_command_is_undone_and_once(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    executor.begins_another_command()
    executor.says('rename "~/Downloads/notes.txt" "To do"')
    executor.says("key cmd+z")
    executor.says("key cmd+z")

    assert (home / "Downloads" / "notes.txt").exists() and (home / "Downloads" / "Ticket.pdf").exists()
    assert executor.sent == ["cmd+z"]


def test_an_undo_after_work_in_an_app_is_for_that_app(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    executor.says("key a")
    executor.says("key cmd+z")

    assert executor.sent == ["a", "cmd+z"] and (home / "Downloads" / "Ticket.pdf").exists()


def test_an_undo_with_no_work_on_files_goes_to_the_app() -> None:
    executor = KeyExecutor()
    executor.says("key cmd+z")

    assert executor.sent == ["cmd+z"]


def test_an_undo_that_cannot_be_done_says_why_and_presses_nothing(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('move_file "~/Downloads/scan.pdf" "~/Documents"')
    (home / "Downloads" / "scan.pdf").write_text("a new one")

    result = executor.says("key cmd+z")

    assert result.status == FAILED and "is already there" in result.detail
    assert (home / "Documents" / "scan.pdf").exists() and executor.sent == []


def test_a_stop_is_heard_before_an_undo(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    executor.stop.set()

    assert executor.says("key cmd+z").status == STOPPED
    assert (home / "Downloads" / "Ticket.pdf").exists()


def test_old_work_is_not_undone_by_surprise() -> None:
    now = [0.0]
    undo = FileUndo(lambda: now[0])
    undo.did(['trash "~/a.txt"'], None)
    now[0] = RECENT_IN_SECONDS + 1

    assert undo.take() == []
