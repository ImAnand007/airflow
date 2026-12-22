from __future__ import annotations

from dataclasses import replace

from runtime.notebook import MAX_READS, PageReads
from runtime.notebook.limits import MOST_PLACES, PLACE_CHARS
from runtime.pagenote import page_note
from runtime.progress.returns import FIRST_PLACE, Returns
from tests.support.longtask_fakes import Snapshot
from tests.support.visits import NotedPlanner, PageSession, window

OVERVIEW = 'button "Overview"'
OPENED = "Nursery window Open"


def _came_back(*steps: tuple[str, bool]) -> list[str]:
    returns = Returns()
    told = []
    for step, is_known in steps:
        returns.observe(step, has_moved_place=True, is_known=is_known)
        told.append(returns.take())

    return told


def test_a_step_done_again_brings_back_a_place_although_it_shows_something_new() -> None:
    assert _came_back((OVERVIEW, False), ('button "Sensors 3"', False), (f"press {OVERVIEW}", False),
                      ('press button "Sensors 4"', False)) == ["", "", OVERVIEW, 'button "Sensors 4"']


def test_another_step_that_shows_what_was_there_before_brings_the_place_back_and_is_told_once() -> None:
    assert _came_back(("", True), ('button "Close"', True), ('button "Details"', False)) == [FIRST_PLACE, 'button "Close"', ""]

    returns = Returns()
    returns.observe(OVERVIEW, has_moved_place=True, is_known=True)
    returns.observe(OVERVIEW, has_moved_place=False, is_known=True)
    assert (returns.take(), returns.take()) == (OVERVIEW, "")


def _reads(*texts: str) -> PageReads:
    """What is kept of the same place, read once for each of these texts."""
    reads = PageReads()
    for text in texts:
        reads.keep_place(OVERVIEW, lambda text=text: (page_note("Alarm", text), ["Alarm", text]))

    return reads


def test_only_the_last_text_of_a_place_is_kept_and_no_more_than_a_part_of_a_long_one() -> None:
    note, = _reads("Armed in 107", "Armed in 96").turn_notes(controls=False)
    long_note, = _reads("a" * 2 * PLACE_CHARS).turn_notes(controls=False)

    assert "Armed in 96" in note and "last seen after" in note and "Overview" in note
    assert long_note.count("a" * PLACE_CHARS) == 1 and len(long_note) < PLACE_CHARS + 500


def test_what_could_not_be_read_or_is_no_return_is_not_kept() -> None:
    reads = _reads("Armed")

    reads.keep_place('button "Sensors"', lambda: ("Page text: (nothing could be read here)", []))
    reads.keep_place("", lambda: (page_note("Alarm", "Disarmed"), ["Alarm", "Disarmed"]))

    assert len(reads.turn_notes(controls=False)) == 1 and not reads.turn_notes(controls=True)


def test_the_texts_nobody_asked_for_never_push_out_the_reads_of_the_planner() -> None:
    reads = _reads("Armed")
    for number in range(MAX_READS):
        reads.remember(page_note("Notes", f"Asked {number}"), ["Notes", f"Asked {number}"])
    for number in range(MAX_READS):
        reads.keep_place(f'button "Tab {number}"', lambda number=number: (page_note("Tab", f"Tab {number}"), ["Tab", f"Tab {number}"]))

    notes = "\n".join(reads.turn_notes(controls=False))
    assert all(f"Asked {number}" in notes for number in range(MAX_READS))
    assert sum(f">\nTab {number}" in notes for number in range(MAX_READS)) <= MOST_PLACES


class ReadingSession(PageSession):
    def _read(self, cloud: bool) -> tuple[str, list[str]]:
        text = "\n".join(self._read_front(None).texts)

        return page_note("Alarm", text), ["Alarm", text]


def test_a_planner_that_leaves_a_place_it_came_back_to_is_told_what_it_said() -> None:
    names = ("Overview", "Sensors")
    overview: Snapshot = window(*names, texts=["Armed in 90", OPENED])
    pages = {"Overview": overview, "Sensors": window(*names, "Nursery", texts=["Currently configured sensors"])}
    planner = NotedPlanner(["Sensors", "Overview", "Sensors"])
    session = ReadingSession(planner, pages, "Overview")
    session.pages = {**pages, "Overview": replace(overview, texts=["Armed in 80", OPENED])}

    session.handle("Give the window that is open a bypass", "en")

    assert OPENED not in planner.notes[1] and OPENED not in planner.notes[0]
    assert OPENED in planner.notes[3]
