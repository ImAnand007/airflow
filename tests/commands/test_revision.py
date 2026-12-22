import threading
import time

import pytest

import runtime.session as S
from runtime import axtree, live as live_mod, vision
from runtime.actions import LineStream, parse
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, REFUSED, STALE, STOPPED, Result
from runtime.fast import READY, Step
from runtime.live import LiveCommand
from runtime.planner import Call
from runtime.revision import Reply, Revision, is_same_element
from runtime.safety import StopFlag
from runtime.session import Session

NOTES, MAPS, MUSIC = 'open_app "Notes"', 'open_app "Maps"', 'open_app "Music"'


def window(name: str, labels: list[str]) -> Snapshot:
    return Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1}, window=name,
                    elements=[Element(i + 1, "AXButton", "button", label, handle=f"h{i}") for i, label in enumerate(labels)])


class Recorder:
    """An executor that acts on nothing: it remembers each line and the label of what it named."""
    dry_run = False

    def __init__(self, statuses: dict | None = None, stop_on: str = "") -> None:
        self.stop, self.ran, self.statuses, self.stop_on = StopFlag(), [], statuses or {}, stop_on
        self.typed = ""

    def run(self, action, snap, lang, wait=True):
        line = action.line()
        element = snap.get(action.target) if action.target is not None and snap is not None else None
        self.ran.append((line, element.label if element is not None else None))
        if line == self.stop_on:
            self.stop.set()
            return Result(STOPPED, line)
        status = self.statuses.get(line, DONE)
        if status == DONE and action.verb == "type":
            self.typed += action.text
        return Result(status, line)


class Planner:
    """A cloud planner that answers each round with the next reply, made by a callable."""
    cloud = True

    def __init__(self, replies) -> None:
        self.replies, self.calls, self.last = list(replies), [], Call()

    def plan(self, lang, transcript, snap, history):
        self.calls.append(list(history))
        self.last = Call(provider="fake", model="fake")
        reply = self.replies.pop(0) if self.replies else (lambda: parse("done"))
        yield from reply()


class Reader:
    def pump(self, seconds):
        pass


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(S, "watches", lambda: None)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    monkeypatch.setattr(vision, "needed", lambda snap: False)


def planned_session(monkeypatch, replies, executor, screens):
    """A session whose reads of the screen give screens(executor) at the moment they are made."""
    monkeypatch.setattr(S.axtree, "capture", lambda *args, **kwargs: screens(executor))
    planner = Planner(replies)
    return Session(planner, executor, Reader(), log=lambda *_: None), planner


def _draft(executor: Recorder, buttons: list[str]) -> Snapshot:
    if executor.ran and executor.ran[-1] == ("press #2", "Cancel"):
        return window("Mailbox", ["Compose"])

    snapshot = window("Draft", buttons)
    snapshot.binding = Binding("draft-window")
    snapshot.add([Element(len(buttons) + 1, "AXTextArea", "textarea", "Message",
                          focused=True, handle="message", value=executor.typed)])
    if executor.ran and executor.ran[-1][0] == "key cmd+s":
        snapshot.texts = ["Saved"]

    return snapshot


def test_a_line_that_names_an_element_is_not_run_on_a_screen_read_after_its_plan(monkeypatch, quiet):
    executor = Recorder()
    reply = 'key cmd+a\ntype "hola"\npress #2\ndone'
    session, planner = planned_session(monkeypatch, [lambda: parse(reply)], executor,
                                       lambda ex: _draft(ex, ["Delete", "Archive"] if ex.typed else ["Ok", "Cancel"]))

    report = session.handle("replace the message with hola and cancel", "en")

    assert ("press #2", "Archive") not in executor.ran            # #2 was "Cancel" when the reply was written
    assert executor.ran == [("key cmd+a", None), ('type "hola"', None)]
    assert [a["status"] for a in report.actions if a["line"] == "press #2"] == [STALE]
    assert len(planner.calls) == 2                                 # and the round is planned again


def test_a_line_whose_element_is_the_same_on_the_new_read_runs_without_another_plan(monkeypatch, quiet):
    executor = Recorder()
    reply = 'key cmd+a\ntype "hola"\npress #2\ndone'
    session, planner = planned_session(monkeypatch, [lambda: parse(reply)], executor,
                                       lambda ex: _draft(ex, ["Ok", "Cancel", "Help"] if ex.ran else ["Ok", "Cancel"]))

    session.handle("replace the message with hola and cancel", "en")

    assert executor.ran == [("key cmd+a", None), ('type "hola"', None), ("press #2", "Cancel")]
    assert len(planner.calls) == 1


def test_a_line_checked_again_on_the_new_screen_still_chains(monkeypatch, quiet):
    keypad = window("Calc", ["7", "8", "Sumar", "Es igual a"])
    executor = Recorder()
    session, planner = planned_session(monkeypatch, [lambda: parse("press #1\npress #3\npress #2\npress #4\ndone")],
                                       executor, lambda ex: keypad)

    session.handle("siete más ocho", "es")

    assert [label for _, label in executor.ran] == ["7", "Sumar", "8", "Es igual a"] and len(planner.calls) == 1


def rows(items: list[str]) -> Snapshot:
    """A list with one Remove button per item, each its own live element, and a Done button."""
    removes = [Element(i + 1, "AXButton", "button", "Remove", handle=f"remove {item}") for i, item in enumerate(items)]
    return Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1}, window="Cart",
                    elements=removes + [Element(len(items) + 1, "AXButton", "button", "Done", handle="done")])


class RemovingRecorder(Recorder):
    """An executor whose Remove buttons take their row off the list."""

    def __init__(self, items: list[str]) -> None:
        super().__init__()
        self.items, self.removed = list(items), []

    def run(self, action, snap, lang, wait=True):
        element = snap.get(action.target)
        self.removed.append(str(element.handle).removeprefix("remove "))
        self.items.remove(self.removed[-1])
        return super().run(action, snap, lang, wait)


def test_a_line_does_not_chain_onto_another_element_with_the_same_kind_and_label(monkeypatch, quiet):
    executor = RemovingRecorder(["item1", "item2", "item3"])
    session, planner = planned_session(monkeypatch, [lambda: parse("press #1\npress #2\ndone")], executor,
                                       lambda ex: rows(ex.items))

    session.handle("remove the first two", "en")

    assert "item3" not in executor.removed                         # #2 now is item3's Remove: the line is stale
    assert executor.removed == ["item1"] and len(planner.calls) == 2


def test_a_line_on_a_new_read_is_stale_when_its_id_names_another_element_with_the_same_label():
    planned, shifted = rows(["item1", "item2", "item3"]), rows(["item2", "item3"])

    assert not is_same_element(planned, shifted, parse("press #2")[0])
    assert is_same_element(planned, rows(["item1", "item2", "item3"]), parse("press #2")[0])


def test_an_element_read_from_the_pixels_is_the_same_only_where_it_was_read():
    def seen(frame: list) -> Snapshot:
        return Snapshot(app={"bundle_id": "x"}, window="w",
                        elements=[Element(1, "AXStaticText", "text", "Reply", frame=frame, seen=True)])

    assert is_same_element(seen([10, 10, 40, 20]), seen([10, 10, 40, 20]), parse("press #1")[0])
    assert not is_same_element(seen([10, 10, 40, 20]), seen([10, 60, 40, 20]), parse("press #1")[0])


# ------------------------------------------------------------------ one line of one reply runs once
def sent_again(first_part: str, whole: str):
    """A provider whose connection dropped after `first_part` and that sent the reply again."""
    def reply():
        yield from LineStream().feed(first_part)
        stream = LineStream()
        yield from stream.feed(whole)
        yield from stream.finish()
    return reply


def test_a_line_sent_again_after_a_retry_runs_once(monkeypatch, quiet):
    executor = Recorder()
    replies = [sent_again('type "hola"\n', 'type "hola"\nkey cmd+s\ndone')]
    session, planner = planned_session(monkeypatch, replies, executor, lambda ex: _draft(ex, ["Send"]))

    report = session.handle("write hola and save", "en")

    assert [line for line, _ in executor.ran] == ['type "hola"', "key cmd+s"]
    assert report.finished and report.sent_again == 1 and len(planner.calls) == 1


def test_the_same_line_written_twice_in_one_reply_runs_twice(monkeypatch, quiet):
    executor = Recorder()
    replies = [lambda: parse('type "ja"\ntype "ja"\ndone')]
    session, _ = planned_session(monkeypatch, replies, executor, lambda ex: _draft(ex, ["Send"]))

    session.handle("write jaja", "en")

    assert [line for line, _ in executor.ran] == ['type "ja"', 'type "ja"']


# ------------------------------------------------------------------ nothing after a no or a stop
def test_nothing_after_a_refusal_runs_in_the_same_reply(monkeypatch, quiet):
    executor = Recorder(statuses={"press #2": REFUSED})
    screen = window("Mail", ["Message", "Send", "Archive"])
    session, planner = planned_session(monkeypatch, [lambda: parse('press #2\ntype "x"\npress #3\ndone')],
                                       executor, lambda ex: screen)

    report = session.handle("send it and archive", "en")

    assert [line for line, _ in executor.ran] == ["press #2"] and report.refused and len(planner.calls) == 1


def test_nothing_after_a_stop_runs_in_the_same_reply(monkeypatch, quiet):
    executor = Recorder(stop_on='type "x"')
    screen = window("Mail", ["Message", "Send"])
    session, _ = planned_session(monkeypatch, [lambda: parse('type "x"\ntype "y"\nkey cmd+s\ndone')],
                                 executor, lambda ex: screen)

    report = session.handle("write x and y", "en")

    assert [line for line, _ in executor.ran] == ['type "x"'] and report.stopped


# ------------------------------------------------------------------ the pieces
def test_a_change_to_one_clause_leaves_the_others_current():
    revision = Revision()
    first, second, whole = revision.ticket(0), revision.ticket(1), revision.ticket()

    revision.change(1)

    assert revision.is_current(first) and not revision.is_current(second) and not revision.is_current(whole)
    assert revision.is_current(revision.ticket(1))


def test_a_change_to_the_whole_request_ends_every_ticket_given_before_it():
    revision = Revision()
    first = revision.ticket(0)

    revision.change()

    assert not revision.is_current(first) and revision.is_current(revision.ticket(0))


def test_a_stop_ends_every_ticket_given_before_it_even_once_it_is_cleared():
    stop = StopFlag()
    revision = Revision(stop)
    before = revision.ticket(0)

    stop.set()
    during = revision.ticket(0)
    stop.clear()

    assert not revision.is_current(before) and revision.is_current(during)


def test_a_reply_lets_a_line_without_a_position_through_every_time():
    reply = Reply(1, None)

    lines = list(reply.once(iter(parse("key down\nkey down"))))

    assert len(lines) == 2 and reply.sent_again == []


def test_a_line_is_the_same_on_a_new_read_only_when_every_id_it_names_still_names_the_same_element():
    planned = window("w", ["Ok", "Cancel", "Trash"])
    moved = window("w", ["Ok", "Archive", "Trash"])

    assert is_same_element(planned, moved, parse("drag #1 #3")[0])
    assert not is_same_element(planned, moved, parse("drag #1 #2")[0])
    assert is_same_element(planned, moved, parse("key enter")[0])


# ------------------------------------------------------------------ the queue of the fast path
class GatedExecutor(Recorder):
    def __init__(self, gate: threading.Event, statuses: dict | None = None) -> None:
        super().__init__(statuses)
        self.gate, self.browser, self.last_opened = gate, None, None
        self.entered = threading.Event()

    def run(self, action, snap, lang, wait=True):
        self.entered.set()
        self.gate.wait(5)
        return super().run(action, snap, lang, wait)

    def wait_front(self, path, timeout=4.0):
        return True


class Router:
    _memory = None

    def __init__(self, table: dict) -> None:
        self.table = table

    def parse(self, text, lang, final=False, quiet_ms=0.0, site=None):
        return [Step(*step) for step in self.table.get(text, [])]

    def language(self, text, code):
        return code

    def is_task(self, steps, text, code):
        return False

    def task_like(self, text, code):
        return False


class FrontReader:
    def front(self):
        return {"name": "Notes", "path": "/Applications/Notes.app", "bundle_id": "com.apple.Notes"}

    def pump(self, seconds):
        time.sleep(min(seconds, 0.01))


class NoSession:
    def __init__(self) -> None:
        self.reader, self.brain = FrontReader(), object()


@pytest.fixture
def live_quiet(monkeypatch):
    snap = window("Notes", ["b1", "b2"])
    monkeypatch.setattr(axtree, "capture", lambda *args, **kwargs: snap)
    monkeypatch.setattr(live_mod, "config", lambda: {"soft_close_ms": 160, "min_word_confidence": 0.85})
    monkeypatch.setattr(LiveCommand, "_note", lambda self, note, route, r: None)
    monkeypatch.setattr(LiveCommand, "_remember_run", lambda self, rep, complete: None)


def live(table: dict, executor) -> LiveCommand:
    return LiveCommand(NoSession(), executor, router=Router(table), log=lambda *_: None)


def test_a_queued_line_for_words_that_were_corrected_is_dropped(live_quiet):
    partial, final = "open notes and open maps and", "open notes and open music"
    gate = threading.Event()
    executor = GatedExecutor(gate)
    command = live({partial: [(0, "open", READY, NOTES, "open notes"), (1, "open", READY, MAPS, "open maps"),
                              (2, "none", "wait", None, "")],
                    final: [(0, "open", READY, NOTES, "open notes"), (1, "open", READY, MUSIC, "open music")]}, executor)
    command.update(partial, "en")
    command.update(partial, "en")                  # both clauses agreed: Notes runs, Maps waits in the queue
    threading.Timer(0.2, gate.set).start()

    report = command.finish(final, "en")

    assert [line for line, _ in executor.ran] == [NOTES, MUSIC]   # Maps answered words that are no longer the request
    assert report.misfires == [MAPS] and MAPS not in [a["line"] for a in report.actions]


def corrected_while_queued(executor) -> LiveCommand:
    """Notes runs and Maps waits in the queue when the words of the second clause become "open music"."""
    first, corrected, final = "open notes and open maps and", "open notes and open music and", "open notes and open music"
    wait = (2, "none", "wait", None, "")
    return live({first: [(0, "open", READY, NOTES, "open notes"), (1, "open", READY, MAPS, "open maps"), wait],
                 corrected: [(0, "open", READY, NOTES, "open notes"), (1, "open", READY, MUSIC, "open music"), wait],
                 final: [(0, "open", READY, NOTES, "open notes"), (1, "open", READY, MUSIC, "open music")]}, executor)


def test_a_queued_line_a_newer_partial_contradicts_never_runs(live_quiet):
    gate = threading.Event()
    executor = GatedExecutor(gate)
    command = corrected_while_queued(executor)
    command.update("open notes and open maps and", "en")
    command.update("open notes and open maps and", "en")
    assert executor.entered.wait(5)                # Notes is running, Maps waits in the queue

    command.update("open notes and open music and", "en")
    command.update("open notes and open music and", "en")
    gate.set()
    command.finish("open notes and open music", "en")

    assert [line for line, _ in executor.ran] == [NOTES, MUSIC]


def test_a_queued_line_is_kept_when_the_contradiction_is_not_a_fresh_decode(live_quiet):
    gate = threading.Event()
    executor = GatedExecutor(gate)
    command = corrected_while_queued(executor)
    command.update("open notes and open maps and", "en")
    command.update("open notes and open maps and", "en")
    assert executor.entered.wait(5)

    command.update("open notes and open music and", "en", fresh=False)
    gate.set()
    command.q.join()

    assert [line for line, _ in executor.ran] == [NOTES, MAPS]


def test_nothing_queued_after_a_stop_reaches_the_executor(live_quiet):
    partial = "open notes and open maps and"
    gate = threading.Event()
    executor = GatedExecutor(gate)
    command = live({partial: [(0, "open", READY, NOTES, "open notes"), (1, "open", READY, MAPS, "open maps"),
                              (2, "none", "wait", None, "")]}, executor)
    command.update(partial, "en")
    command.update(partial, "en")
    assert executor.entered.wait(5)                # Notes is running, Maps waits in the queue
    executor.stop.set()                            # the user's hand on the mouse
    gate.set()

    command.q.join()

    assert [line for line, _ in executor.ran] == [NOTES]


def test_nothing_queued_after_a_refusal_runs(live_quiet):
    partial = "open notes and open maps and"
    gate = threading.Event()
    executor = GatedExecutor(gate, statuses={NOTES: REFUSED})
    command = live({partial: [(0, "open", READY, NOTES, "open notes"), (1, "open", READY, MAPS, "open maps"),
                              (2, "none", "wait", None, "")]}, executor)
    command.update(partial, "en")
    command.update(partial, "en")
    threading.Timer(0.1, gate.set).start()

    report = command.finish(partial, "en")

    assert [line for line, _ in executor.ran] == [NOTES] and report.refused


@pytest.mark.parametrize(("was_enabled", "is_enabled", "is_same"), [(False, True, True), (True, False, False)])
def test_a_control_the_step_before_enabled_is_still_the_one_the_line_names(
        was_enabled: bool, is_enabled: bool, is_same: bool) -> None:
    def save(enabled: bool) -> Snapshot:
        return Snapshot(app={"bundle_id": "x"}, window="w",
                        elements=[Element(1, "AXButton", "button", "Save", enabled=enabled, handle="save")])

    assert is_same_element(save(was_enabled), save(is_enabled), parse("press #1")[0]) is is_same
