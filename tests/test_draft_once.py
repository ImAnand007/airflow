from __future__ import annotations

import gc
import threading
import weakref

import pytest

from runtime.actions import Action, parse_line
from runtime.axtree import Snapshot
from runtime.draft import Draft, Drafter
from runtime.planner import BrainError

SNAP = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes"}, window="Notes")
NOTES = parse_line('open_app "Notes"')
MAPS = parse_line('open_app "Maps"')
DONE = parse_line("done")


def test_an_abandoned_draft_does_not_yield_buffered_actions() -> None:
    buffered, gate = threading.Event(), threading.Event()

    def plan():
        yield NOTES
        buffered.set()
        gate.wait(2)
        yield MAPS

    drafter = Drafter()
    assert drafter.ask("open notes", "en", SNAP, plan)
    draft = drafter.take("open notes")
    assert draft is not None and buffered.wait(2)
    cursor = draft.lines()

    draft.abandon()
    gate.set()

    assert draft.is_abandoned
    assert list(cursor) == []
    assert list(draft.lines()) == []


def test_a_superseded_draft_does_not_yield_buffered_actions() -> None:
    buffered, gate, closed = threading.Event(), threading.Event(), threading.Event()

    def old_plan():
        try:
            yield NOTES
            buffered.set()
            gate.wait(2)
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, old_plan)
    old = drafter.take("open notes and maps")
    assert old is not None and buffered.wait(2)
    cursor = old.lines()

    assert drafter.ask("open maps", "en", SNAP, lambda: iter([MAPS]))
    gate.set()

    assert closed.wait(2) and old.is_abandoned
    assert list(cursor) == []
    assert list(old.lines()) == []


def test_lines_returns_one_cursor_and_never_replays_consumed_actions() -> None:
    drafter = Drafter()
    assert drafter.ask("open notes", "en", SNAP, lambda: iter([NOTES, DONE]))
    draft = drafter.take("open notes")
    assert draft is not None

    lines = draft.lines()
    assert draft.lines() is lines
    assert next(lines) is NOTES
    assert next(lines) is DONE

    assert draft.lines() is lines
    assert list(draft.lines()) == []


def test_a_done_line_is_delivered_and_stops_pulling_more() -> None:
    pulled: list[str] = []
    closed = threading.Event()

    def plan():
        try:
            pulled.append("notes")
            yield NOTES
            pulled.append("done")
            yield DONE
            pulled.append("maps")
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes", "en", SNAP, plan)
    draft = drafter.take("open notes")
    assert draft is not None

    assert list(draft.lines()) == [NOTES, DONE]
    assert closed.wait(2)
    assert pulled == ["notes", "done"]


def test_a_reader_receives_a_buffered_line_and_then_the_planner_error() -> None:
    waiting, gate = threading.Event(), threading.Event()

    def plan():
        yield NOTES
        waiting.set()
        gate.wait(2)
        raise BrainError("the connection went away")

    drafter = Drafter()
    assert drafter.ask("open notes", "en", SNAP, plan)
    draft = drafter.take("open notes")
    assert draft is not None

    lines = draft.lines()
    assert next(lines) is NOTES
    assert waiting.wait(2)
    gate.set()

    with pytest.raises(BrainError, match="the connection went away"):
        next(lines)
    assert draft.is_done


def test_marking_the_draft_closed_releases_a_waiting_reader() -> None:
    started, gate, closed = threading.Event(), threading.Event(), threading.Event()

    def plan():
        try:
            yield NOTES
            started.set()
            gate.wait(2)
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, plan)
    draft = drafter.take("open notes and maps")
    assert draft is not None
    got: list[Action] = []
    read_first, reader_done = threading.Event(), threading.Event()

    def read() -> None:
        try:
            for action in draft.lines():
                got.append(action)
                read_first.set()
        finally:
            reader_done.set()

    reader = threading.Thread(target=read)
    reader.start()
    assert started.wait(2) and read_first.wait(2)

    draft.mark_closed()

    assert reader_done.wait(2)
    gate.set()
    assert closed.wait(2)
    with draft._changed:
        assert draft._changed.wait_for(lambda: draft.is_closed, 2)
    reader.join(2)
    assert got == [NOTES] and draft.is_closed


def test_closing_the_cursor_releases_a_waiting_reader() -> None:
    started, gate, closed = threading.Event(), threading.Event(), threading.Event()

    def plan():
        try:
            yield NOTES
            started.set()
            gate.wait(2)
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, plan)
    draft = drafter.take("open notes and maps")
    assert draft is not None
    cursor = draft.lines()
    got: list[Action] = []
    read_first, reader_done = threading.Event(), threading.Event()

    def read() -> None:
        try:
            for action in cursor:
                got.append(action)
                read_first.set()
        finally:
            reader_done.set()

    reader = threading.Thread(target=read)
    reader.start()
    assert started.wait(2) and read_first.wait(2)

    cursor.close()

    assert reader_done.wait(2)
    gate.set()
    assert closed.wait(2)
    with draft._changed:
        assert draft._changed.wait_for(lambda: draft.is_closed, 2)
    reader.join(2)
    assert got == [NOTES] and draft.is_closed


def test_the_lock_is_not_held_while_the_planner_yields() -> None:
    inside, gate, closed = threading.Event(), threading.Event(), threading.Event()

    def plan():
        try:
            yield NOTES
            inside.set()
            gate.wait(2)
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, plan)
    draft = drafter.take("open notes and maps")
    assert draft is not None
    lines = draft.lines()
    assert next(lines) is NOTES
    assert inside.wait(2)

    abandoner = threading.Thread(target=draft.abandon)
    abandoner.start()
    abandoner.join(2)
    aborted = not abandoner.is_alive()
    gate.set()

    assert aborted and draft.is_abandoned
    assert closed.wait(2)
    assert list(lines) == []


def test_closing_a_generator_that_fails_preserves_the_error() -> None:
    class FailingClose:
        def __iter__(self) -> FailingClose:
            return self

        def __next__(self) -> Action:
            return NOTES

        def close(self) -> None:
            raise BrainError("close failed")

    draft = Draft("open notes", "en", SNAP)
    draft.attach(FailingClose())

    with pytest.raises(BrainError, match="close failed"):
        draft.close_generator()

    assert draft.is_closed


def test_a_cursor_keeps_its_draft_alive_until_the_cursor_is_dropped() -> None:
    draft = Draft("open notes", "en", SNAP)
    draft.add(NOTES)
    draft.finish()
    cursor = draft.lines()
    draft_ref, cursor_ref = weakref.ref(draft), weakref.ref(cursor)

    del draft
    gc.collect()

    assert draft_ref() is not None
    assert list(cursor) == [NOTES]

    del cursor
    gc.collect()

    assert cursor_ref() is None
    assert draft_ref() is None


def test_an_abandoned_cursor_is_garbage_collected_while_the_draft_lives() -> None:
    draft = Draft("open notes", "en", SNAP)
    cursor = draft.lines()
    cursor_ref = weakref.ref(cursor)
    draft.abandon()

    del cursor
    gc.collect()

    assert cursor_ref() is None
    assert list(draft.lines()) == []
