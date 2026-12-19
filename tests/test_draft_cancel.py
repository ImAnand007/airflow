import threading
from collections.abc import Iterator

from runtime.actions import Action, parse_line
from runtime.axtree import Snapshot
from runtime.draft import Drafter

SNAP = Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes"}, window="Notes")
NOTES = parse_line('open_app "Notes"')
MAPS = parse_line('open_app "Maps"')
DONE = parse_line("done")


class BlockingPlan:
    def __init__(self, started: threading.Event, gate: threading.Event, closed: threading.Event) -> None:
        self.started = started
        self.gate = gate
        self.closed = closed
        self.pulled: list[str] = []
        self.close_threads: list[int] = []
        self.plan_thread = 0
        self._step = 0
        self._is_closed = False

    def __iter__(self) -> "BlockingPlan":
        return self

    def __next__(self) -> Action:
        if self._is_closed:
            raise StopIteration

        if self.plan_thread == 0:
            self.plan_thread = threading.get_ident()

        if self._step == 0:
            self._step = 1
            self.pulled.append("first")
            return NOTES

        if self._step == 1:
            self._step = 2
            self.started.set()
            self.gate.wait(2)
            self.pulled.append("second")
            return MAPS

        self.pulled.append("after second")
        return DONE

    def close(self) -> None:
        self.close_threads.append(threading.get_ident())
        self._is_closed = True
        self.closed.set()


def test_closing_lines_signals_the_drafter_to_stop_and_drops_a_pending_line() -> None:
    started, gate, closed = threading.Event(), threading.Event(), threading.Event()
    pulled: list[str] = []

    def plan() -> Iterator[Action]:
        try:
            pulled.append("first")
            yield NOTES
            started.set()
            gate.wait(2)
            pulled.append("second")
            yield MAPS
            pulled.append("third")
            yield DONE
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, plan)
    draft = drafter.take("open notes and maps")
    assert draft is not None
    lines = draft.lines()
    assert next(lines) is NOTES
    assert started.wait(2)

    lines.close()
    gate.set()

    assert closed.wait(2)
    assert pulled == ["first", "second"]
    assert draft.is_closed and not draft.is_abandoned
    assert list(draft.lines()) == [NOTES]


def test_closing_lines_before_reading_signals_the_drafter_to_stop() -> None:
    started, gate, closed = threading.Event(), threading.Event(), threading.Event()
    pulled: list[str] = []

    def plan() -> Iterator[Action]:
        try:
            pulled.append("first")
            yield NOTES
            started.set()
            gate.wait(2)
            pulled.append("second")
            yield MAPS
            pulled.append("third")
            yield DONE
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, plan)
    draft = drafter.take("open notes and maps")
    assert draft is not None
    assert started.wait(2)

    draft.lines().close()
    gate.set()

    assert closed.wait(2)
    assert pulled == ["first", "second"]
    assert draft.is_closed and not draft.is_abandoned


def test_consuming_a_done_line_stops_the_drafter_before_pulling_more() -> None:
    closed = threading.Event()
    pulled: list[str] = []

    def plan() -> Iterator[Action]:
        try:
            pulled.append("first")
            yield NOTES
            pulled.append("done")
            yield DONE
            pulled.append("after done")
            yield MAPS
        finally:
            closed.set()

    drafter = Drafter()
    assert drafter.ask("open notes", "en", SNAP, plan)
    draft = drafter.take("open notes")
    assert draft is not None

    assert list(draft.lines()) == [NOTES, DONE]

    assert closed.wait(2)
    assert pulled == ["first", "done"]
    assert draft.is_closed


def test_abandon_stops_without_closing_the_generator_from_another_thread() -> None:
    started, gate, closed = threading.Event(), threading.Event(), threading.Event()
    plan = BlockingPlan(started, gate, closed)
    drafter = Drafter()
    assert drafter.ask("open notes and maps", "en", SNAP, lambda: plan)
    draft = drafter.take("open notes and maps")
    assert draft is not None
    got: list[Action] = []
    reader_done = threading.Event()

    def read() -> None:
        try:
            for action in draft.lines():
                got.append(action)
        finally:
            reader_done.set()

    reader = threading.Thread(target=read)
    reader.start()
    assert started.wait(2)

    draft.abandon()

    assert reader_done.wait(2)
    assert got == [NOTES]
    assert not closed.is_set()
    gate.set()
    assert closed.wait(2)
    reader.join(2)
    assert plan.close_threads == [plan.plan_thread]
    assert plan.pulled == ["first", "second"]
    assert draft.is_closed and draft.is_abandoned
