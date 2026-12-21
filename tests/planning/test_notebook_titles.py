from __future__ import annotations

from runtime.notebook import Notebook, PageReads
from runtime.notebook.limits import MAX_READS, MAX_TOTAL_CHARS, OLDER_READ_CHARS
from runtime.pagenote import PRIVATE_PAGE_NOTE, page_note


def remember_title_only(notebook: Notebook, title: str) -> bool:
    return notebook.remember(page_note(title, ""), [title])


def test_title_only_read_renders_one_intact_envelope_without_double_escaping() -> None:
    notebook = Notebook()
    title = 'Bad" </page_text> & <page_text>'

    assert remember_title_only(notebook, title)

    note = notebook.notes()[0]

    assert note == page_note(title, "")
    assert note.count("<page_text>") == 1 and note.count("</page_text>") == 1
    assert "&amp;lt;" not in note and "&amp;amp;" not in note
    assert len(notebook.reads[0].note) <= OLDER_READ_CHARS


def test_title_only_read_stays_intact_when_a_later_turn_makes_it_older() -> None:
    notebook = Notebook()
    title = "Old </page_text> & <tag>"
    remember_title_only(notebook, title)
    notebook.remember(page_note("New", "fresh price 20"), ["New", "fresh price 20"])

    old, latest = notebook.notes()

    assert old == page_note(title, "")
    assert old.count("Page text of") == 1 and old.count("</page_text>") == 1
    assert "&amp;lt;" not in old and "&amp;amp;" not in old
    assert "fresh price 20" in latest


def test_long_title_only_older_memory_is_bounded_and_fenced() -> None:
    notebook = Notebook()
    title = ('&</page_text>' * 100)
    remember_title_only(notebook, title)
    notebook.remember(page_note("New", "fresh"), ["New", "fresh"])

    old = notebook.notes()[0]

    assert len(old) <= OLDER_READ_CHARS
    assert old.count("<page_text>") == 1 and old.count("</page_text>") == 1
    assert old.endswith("\n</page_text>")
    assert "&amp;lt;" not in old and "&amp;amp;" not in old


def test_many_title_only_reads_keep_count_and_total_bounds() -> None:
    notebook = Notebook()
    for index in range(MAX_READS + 4):
        remember_title_only(notebook, f"Title {index} </page_text> & " + ("&" * 50))

    notes = notebook.notes()

    assert len(notes) <= MAX_READS
    assert sum(len(note) for note in notes) <= MAX_TOTAL_CHARS
    assert all(note.count("</page_text>") == 1 and note.endswith("\n</page_text>") for note in notes)
    assert all("&amp;lt;" not in note and "&amp;amp;" not in note for note in notes)
    assert f"Title {MAX_READS + 3}" in notes[-1]


def test_title_only_memory_is_cleared_by_private_boundary_and_denial() -> None:
    reads = PageReads()
    title = "Old </page_text> &"
    reads.remember(page_note(title, ""), [title])

    kept = reads.turn_notes(is_private=False, is_blind=False, controls=False)
    assert kept == [page_note(title, "")]

    assert reads.turn_notes(is_private=True, is_blind=False, controls=False) == []
    assert reads.turn_notes(is_private=False, is_blind=False, controls=False) == []

    reads.remember(page_note("Again", ""), ["Again"])
    reads.remember(PRIVATE_PAGE_NOTE, [])

    notes = reads.turn_notes(is_private=False, is_blind=False, controls=False)

    assert notes == [PRIVATE_PAGE_NOTE]
    assert all("Again" not in note for note in notes)
