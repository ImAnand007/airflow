from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import host
from runtime.actions import parse_line
from runtime.executor import DONE, FAILED, STOPPED, Executor, Result
from runtime.fast import config
from runtime.files.undoing import RECENT_IN_SECONDS, FileUndo
from tests.files.disk import FakeTrash
from tests.files.test_running import NoReader


class Front(NoReader):
    """An app in front that the person changes."""

    def __init__(self) -> None:
        self.app = "org.example.app"

    def actual_front(self) -> dict[str, object]:
        """The app that the person is in."""
        return {"pid": 99, "bundle_id": self.app}


class KeyExecutor(Executor):
    """Says which keys would have gone to the app in front instead of sending them."""

    def __init__(self) -> None:
        super().__init__(Front(), "direct")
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


@pytest.mark.parametrize(("name", "new_name"), [("README", "README.md"), ("level.xyz9", "level.pdf")])
def test_an_undo_gives_back_a_name_that_ends_in_no_known_extension(home: Path, name: str, new_name: str) -> None:
    (home / "Documents" / name).write_text("")
    executor = KeyExecutor()
    executor.says(f'rename "~/Documents/{name}" "{new_name}"')

    assert executor.says("key cmd+z").status == DONE
    assert [path.name for path in (home / "Documents").iterdir()] == [name]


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


@pytest.mark.parametrize("line", [
    'open_app "Notes"', 'open_url "https://example.org"', 'open_path "~/Downloads"', 'save "~/a.txt"', "window left",
    "tab new", "back"])
def test_an_undo_after_a_later_command_did_something_else_is_for_the_app(home: Path, line: str) -> None:
    executor = KeyExecutor()
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    executor.begins_another_command()
    executor.file_undo.saw(parse_line(line).verb, executor.vault)
    executor.says("key cmd+z")

    assert executor.sent == ["cmd+z"] and (home / "Downloads" / "Ticket.pdf").exists()


def test_showing_the_folder_in_the_same_command_leaves_the_undo_for_the_files(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    executor.file_undo.saw("open_path", executor.vault)

    assert executor.says("key cmd+z").status == DONE and (home / "Downloads" / "scan.pdf").exists()


def test_an_undo_in_another_app_is_for_that_app(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    executor.reader.app = "org.example.notes"
    executor.says("key cmd+z")

    assert executor.sent == ["cmd+z"] and (home / "Downloads" / "Ticket.pdf").exists()


def test_an_undo_where_the_person_went_to_look_at_the_files_is_for_them(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    executor.reader.app = config()["file_browser_bundles"][0]

    assert executor.says("key cmd+z").status == DONE and (home / "Downloads" / "scan.pdf").exists()


def test_what_nobody_asked_for_as_one_command_is_undone_one_line_at_a_time(home: Path) -> None:
    executor = KeyExecutor()
    executor.vault = None
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    executor.says('rename "~/Downloads/notes.txt" "To do"')
    executor.says("key cmd+z")

    assert (home / "Downloads" / "notes.txt").exists() and (home / "Downloads" / "Ticket.pdf").exists()


def test_a_file_that_cannot_go_back_does_not_keep_the_others_from_it(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('rename "~/Downloads/notes.txt" "To do"')
    executor.says('rename "~/Downloads/scan.pdf" "Ticket"')
    (home / "Downloads" / "scan.pdf").write_text("a new one")

    result = executor.says("key cmd+z")

    assert result.status == FAILED and "is already there" in result.detail
    assert (home / "Downloads" / "notes.txt").exists() and (home / "Downloads" / "Ticket.pdf").exists()

    (home / "Downloads" / "scan.pdf").unlink()

    assert executor.says("key cmd+z").status == DONE and executor.sent == []
    assert (home / "Downloads" / "scan.pdf").read_text() == "a scan"


def test_a_folder_is_not_put_in_the_trash_with_a_file_that_did_not_go_back(home: Path) -> None:
    executor = KeyExecutor()
    executor.says('make_folder "~/Trips"')
    executor.says('move_file "~/Downloads/scan.pdf" "~/Trips"')
    (home / "Downloads" / "scan.pdf").write_text("a new one")

    assert executor.says("key cmd+z").status == FAILED
    assert (home / "Trips" / "scan.pdf").read_text() == "a scan"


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

    executor.stop.clear()

    assert executor.says("key cmd+z").status == DONE and (home / "Downloads" / "scan.pdf").exists()


def test_old_work_is_not_undone_by_surprise() -> None:
    now = [0.0]
    undo = FileUndo(lambda: now[0])
    undo.did(['trash "~/a.txt"'], None)
    now[0] = RECENT_IN_SECONDS + 1

    assert undo.take() == []
