from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import host, preferences
from runtime.executor import Executor
from runtime.fast import config
from runtime.judging.evidence import EvidenceRequest, evidence_for
from runtime.session_types import Report
from tests.files.disk import FakeTrash
from tests.vision.test_session_marking import MarkSession, World


@pytest.fixture(autouse=True)
def this_disk(disk: FakeTrash, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    preferences.reset()
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": False})
    host.set_host(SimpleNamespace(files=disk))
    yield
    host.set_host(None)
    preferences.reset()


def ran(replies: list[str], *, sees_content: bool = True) -> tuple[MarkSession, Report]:
    world = World()
    session = MarkSession(world, replies)
    session.planner.sees_content = sees_content
    session.ex = Executor(world.reader, "direct")

    return session, session.handle("rename the scan and tidy up", "en", max_rounds=4)


def test_several_files_are_done_in_one_reply(home: Path) -> None:
    session, report = ran(['make_folder "~/Documents/Trips"\nmove_file "~/Downloads/scan.pdf" "~/Documents/Trips"\n'
                           'rename "~/Downloads/notes.txt" "To do"\ndone'])

    assert (home / "Documents" / "Trips" / "scan.pdf").exists() and (home / "Downloads" / "To do.txt").exists()
    assert report.finished and not report.error and len(session.planner.turns) == 1


def test_the_history_says_what_a_file_is_called_now_and_how_to_undo_it() -> None:
    session, _ = ran(['rename "~/Downloads/scan.pdf" "Invoice"\nlook', "done"])
    told = session.planner.turns[1]["history"][0]

    assert "it is ~/Downloads/Invoice.pdf now" in told
    assert told.endswith('to undo: rename "~/Downloads/Invoice.pdf" "scan.pdf"')


def test_a_list_ends_the_reply_and_comes_with_the_next_turn(home: Path) -> None:
    session, _ = ran(['list_folder "~/Downloads"\ntrash "~/Downloads/scan.pdf"', "done"])
    first, second = session.planner.turns[:2]

    assert (home / "Downloads" / "scan.pdf").exists()
    assert not any("scan.pdf" in note for note in first["notes"])
    assert any('"scan.pdf"' in note and '"notes.txt"' in note for note in second["notes"])


def test_a_line_that_fails_stops_the_reply_and_says_why(home: Path) -> None:
    session, _ = ran(['trash "~/Downloads/none.pdf"\ntrash "~/Downloads/scan.pdf"', "done"])

    assert (home / "Downloads" / "scan.pdf").exists()
    assert "there is nothing at ~/Downloads/none.pdf" in session.planner.turns[1]["history"][0]


def test_a_planner_told_only_names_of_controls_is_told_no_name_of_a_file() -> None:
    session, _ = ran(['list_folder "~/Downloads"', 'rename "~/Downloads/scan.pdf" "Invoice"\nlook', "done"],
                     sees_content=False)

    said = [text for turn in session.planner.turns for text in (*turn["history"], *turn["notes"])]
    assert "rename" in session.planner.turns[2]["history"]
    assert not any("Invoice" in text or "scan.pdf" in text for text in said)


def test_the_check_of_the_end_is_given_what_was_read_from_the_disk() -> None:
    _, report = ran(['rename "~/Downloads/scan.pdf" "Invoice"\ndone'])

    assert "done: it is ~/Downloads/Invoice.pdf now" in evidence_for(EvidenceRequest(report)).text
