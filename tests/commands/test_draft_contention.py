from __future__ import annotations

import gc
import threading
import weakref
from collections.abc import Iterator

from runtime.actions import Action, parse_line
from runtime.axtree import Snapshot
from runtime.draft import Draft, Drafter

SNAP = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes"}, window="Notes")
NOTES = parse_line('open_app "Notes"')
MAPS = parse_line('open_app "Maps"')


def wait_inside_cursor(draft: Draft, ready: threading.Event) -> None:
    assert ready.wait(2)

    with draft._changed:
        pass


def start_reader(draft: Draft, cursor: Iterator[Action], ready: threading.Event,
                 results: list[Action]) -> threading.Thread:
    def read() -> None:
        with draft._changed:
            ready.set()
            results.append(next(cursor))

    reader = threading.Thread(target=read)
    reader.start()
    return reader


def test_two_readers_sharing_a_cursor_each_consume_one_action() -> None:
    gate, closed = threading.Event(), threading.Event()
    results: list[Action] = []

    def plan() -> Iterator[Action]:
        try:
            gate.wait(2)
            yield NOTES
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, plan)
    draft = drafter.take("open notes and maps")
    assert draft is not None
    cursor = draft.lines()

    first_ready, second_ready = threading.Event(), threading.Event()
    first = start_reader(draft, cursor, first_ready, results)
    wait_inside_cursor(draft, first_ready)
    second = start_reader(draft, cursor, second_ready, results)
    wait_inside_cursor(draft, second_ready)

    gate.set()

    first.join(2)
    second.join(2)
    assert not first.is_alive() and not second.is_alive()
    assert closed.wait(2)
    assert sorted(action.line() for action in results) == ['open_app "Maps"', 'open_app "Notes"']
    assert list(cursor) == []


def test_closing_a_cursor_while_a_reader_waits_does_not_deliver_a_buffered_action() -> None:
    draft = Draft("open notes", "en", SNAP)
    cursor = draft.lines()
    ready, stopped = threading.Event(), threading.Event()
    results: list[Action] = []

    def read() -> None:
        try:
            with draft._changed:
                ready.set()
                results.append(next(cursor))
        except StopIteration:
            stopped.set()

    reader = threading.Thread(target=read)
    reader.start()
    wait_inside_cursor(draft, ready)

    with draft._changed:
        draft.add(NOTES)
        cursor.close()

    assert stopped.wait(2)
    reader.join(2)
    assert not reader.is_alive()
    assert results == []


def test_a_garbage_collected_cursor_stops_the_producer() -> None:
    started, gate, closed = threading.Event(), threading.Event(), threading.Event()
    pulled: list[str] = []

    def plan() -> Iterator[Action]:
        try:
            pulled.append("notes")
            yield NOTES
            started.set()
            gate.wait(2)
            pulled.append("maps")
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, plan)
    draft = drafter.take("open notes and maps")
    assert draft is not None
    cursor = draft.lines()
    assert next(cursor) is NOTES
    assert started.wait(2)
    cursor_ref = weakref.ref(cursor)

    del cursor
    gc.collect()

    assert cursor_ref() is None
    assert not draft.should_stream()
    gate.set()
    assert closed.wait(2)
    with draft._changed:
        assert draft._changed.wait_for(lambda: draft.is_closed, 2)
    assert pulled == ["notes", "maps"]
