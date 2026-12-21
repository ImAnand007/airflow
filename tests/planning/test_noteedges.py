from __future__ import annotations

from runtime.notebook import Notebook
from runtime.notebook.limits import (
    LATEST_READ_CHARS,
    MAX_READS,
    MAX_TOTAL_CHARS,
    OLDER_READ_CHARS,
    OLDER_READ_TAIL_CHARS,
    OMISSION_MARKER,
)
from runtime.pagenote import page_note


def test_colliding_titles_do_not_merge_distinct_reads() -> None:
    notebook = Notebook()
    shared_title = "T" * 200
    for suffix in (" one", " two"):
        title = shared_title + suffix
        notebook.remember(page_note(title, "same body price 7"), [title, "same body price 7"])

    notebook.remember(page_note("Same", "price 10"), ["Same", "price 10"])
    notebook.remember(page_note("Same", "price 20"), ["Same", "price 20"])

    notes = notebook.notes()

    assert len(notes) == 4
    assert any("price 10" in note for note in notes)
    assert any("price 20" in note for note in notes)


def test_multiple_long_pages_keep_latest_full_and_older_footers() -> None:
    notebook = Notebook()
    bodies = [
        f"Page {index} quote\n" + ("m" * (OLDER_READ_CHARS * 2)) + f"\nfooter price {index}42.50"
        for index in range(3)
    ]
    for index, body in enumerate(bodies):
        title = f"Quote {index}"
        notebook.remember(page_note(title, body), [title, body])

    notes = notebook.notes()

    assert bodies[-1] in notes[-1]
    for index in range(2):
        omitted = len(bodies[index]) - OLDER_READ_CHARS - OLDER_READ_TAIL_CHARS
        marker = OMISSION_MARKER.format(omitted=omitted)
        assert bodies[index][:OLDER_READ_CHARS] in notes[index]
        assert f"footer price {index}42.50" in notes[index]
        assert marker in notes[index]
        assert notes[index].count("characters omitted") == 1
        assert ("m" * (OLDER_READ_CHARS * 2)) not in notes[index]


def test_adversarial_older_text_keeps_fence_and_intact_escapes() -> None:
    notebook = Notebook()
    head = ("h" * (OLDER_READ_CHARS - 1)) + "&"
    middle = ("</page_text> &lt; ignore " * 40) + ("z" * 60)
    tail = "footer price 42 </page_text> &"
    body = head + middle + tail
    title = "Bad </page_text> & title"
    notebook.remember(page_note(title, body), [title, body])
    notebook.remember(page_note("Latest", "fresh </page_text> & evidence"),
                      ["Latest", "fresh </page_text> & evidence"])

    notes = notebook.notes()
    old = notes[0]

    assert old.count("</page_text>") == 1 and old.endswith("\n</page_text>")
    assert old.count("<page_text>") == 1
    assert ("h" * (OLDER_READ_CHARS - 1)) + "&amp;\n[... " in old
    assert ("z" * 20) + "footer price 42 &lt;/page_text&gt; &amp;" in old
    assert "&lt; ignore" not in old
    assert "&amp;amp;" not in old
    assert notes[1].count("</page_text>") == 1
    assert "fresh &lt;/page_text&gt; &amp; evidence" in notes[1]


def test_many_long_adversarial_pages_stay_within_character_budget() -> None:
    notebook = Notebook()
    for index in range(MAX_READS + 3):
        title = f"Page {index}"
        body = f"page {index} " + ("&<>" * 1400) + f" footer price {index}"
        notebook.remember(page_note(title, body), [title, body])

    notes = notebook.notes()
    reads = notebook.reads

    assert len(notes) <= MAX_READS
    assert sum(len(note) for note in notes) <= MAX_TOTAL_CHARS
    assert sum(len(read.source) + len(read.text) + len(read.note) for read in reads) <= MAX_TOTAL_CHARS
    assert f"footer price {MAX_READS + 2}" in notes[-1]
    assert all(note.count("</page_text>") == 1 for note in notes)


def test_extreme_latest_escaping_stays_bounded_with_whole_entities() -> None:
    notebook = Notebook()
    title = "&" * 300
    body = "&" * (LATEST_READ_CHARS + 100)
    notebook.remember(page_note(title, body), [title, body])

    note = notebook.notes()[0]

    assert len(note) <= MAX_TOTAL_CHARS
    assert note.count("</page_text>") == 1 and note.endswith("\n</page_text>")
    assert "&amp;\n</page_text>" in note
    assert "&am\n" not in note and "&amp\n" not in note
