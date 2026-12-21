"""The incremental exchange: bounded, reset on a boundary, private or unknown screen, and
compatible with a first plan made while speaking. Fakes only: no Mac, no network."""
from __future__ import annotations

from collections.abc import Iterator

import runtime.fast as F
from runtime import treediff
from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.executor import Executor
from runtime.planner import Call
from runtime.safety import AllowAll
from runtime.session import FrontContext, Report, Session


def page(elements: list[Element], name: str = "Safari", bundle: str = "com.apple.Safari",
         window: str = "Docs") -> Snapshot:
    return Snapshot(app={"name": name, "bundle_id": bundle}, window=window, elements=list(elements))


def controls(count: int, first: int = 1) -> list[Element]:
    return [Element(i, "AXButton", "button", f"Control number {i} with a long name")
            for i in range(first, first + count)]


def screen() -> Snapshot:
    return Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1}, window="W",
                    elements=[Element(1, "AXButton", "button", "Ok", handle="h")])


# ------------------------------------------------------------------- a delta that can be trusted

def test_a_delta_needs_a_known_app_on_both_sides():
    before = Snapshot(app={}, elements=[Element(1, "AXButton", "button", "A")])
    after = Snapshot(app={}, elements=[Element(1, "AXButton", "button", "A")])

    change = treediff.diff(before, after)

    assert not change.same_place
    assert treediff.render(change, after) == ""


def test_a_change_of_place_sends_the_whole_screen_with_current_ids():
    conversation = Conversation("SYS")
    safari = page([Element(1, "AXButton", "button", "Reload")])
    notes = page([Element(7, "AXButton", "button", "New Note")], name="Notes", bundle="com.apple.Notes")

    conversation.ask("es", "t", safari, [], [], private=False, values=True)
    conversation.answered("done")
    conversation.ask("es", "t", notes, [], [], private=False, values=True)

    content = conversation.messages[-1]["content"]
    assert "The screen now:" in content
    assert '#7 button "New Note"' in content
    assert "Since the last step" not in content


# ------------------------------------------------------------------------------- privacy

def test_a_private_screen_is_never_the_baseline_of_the_next_difference():
    conversation = Conversation("SYS")
    public = page([Element(1, "AXButton", "button", "Balance of the person")])
    private = page([Element(1, "AXButton", "button", "Secret account")])
    later = page([Element(2, "AXButton", "button", "Public page")])

    conversation.ask("es", "t", public, [], [], private=False, values=True)
    conversation.answered("done")
    conversation.ask("es", "t", private, [], [], private=True, values=True)
    conversation.answered("done")
    conversation.ask("es", "t", later, [], [], private=False, values=True)

    content = conversation.messages[-1]["content"]
    assert "The screen now:" in content
    assert "Secret account" not in content


# ------------------------------------------------------------------------------- bounded

def test_the_exchange_is_rebuilt_after_the_round_bound():
    conversation = Conversation("SYS", most_rounds=3)
    for step in range(1, 4):
        conversation.ask("es", "t", page([Element(step, "AXButton", "button", f"C{step}")]), [], [],
                         private=False, values=True)
        conversation.answered("done")
    assert len(conversation.messages) == 2 * 3 + 1

    conversation.ask("es", "t", page([Element(4, "AXButton", "button", "C4")]), [], [], private=False, values=True)

    assert conversation.rounds == 1
    assert len(conversation.messages) == 2
    assert conversation.messages[0]["role"] == "system"
    assert '#4 button "C4"' in conversation.messages[-1]["content"]
    assert "Command (the only user request)" in conversation.messages[-1]["content"]


def test_reset_forgets_the_exchange_and_its_baseline():
    conversation = Conversation("SYS")
    conversation.ask("es", "t", page(controls(3)), [], [], private=False, values=True)
    conversation.answered("press #1")

    conversation.reset()

    assert conversation.messages == [{"role": "system", "content": "SYS"}]
    assert conversation.rounds == 0

    conversation.ask("es", "t", page(controls(3)), [], [], private=False, values=True)
    content = conversation.messages[-1]["content"]
    assert "Front app elements" in content and "Command (the only user request)" in content
    assert "Since the last step" not in content


# -------------------------------------------------------------- conversations and compatible planners

class TalkingBrain:
    """A cloud planner that drives the exchange the way runtime/planner.py does: it asks the
    conversation for this round's messages and appends its own reply."""

    cloud = True
    sees_content = True

    def __init__(self, replies: list[str]) -> None:
        self.replies, self.given, self.last = list(replies), [], Call()

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None,
             conversation: Conversation | None = None) -> Iterator[Action]:
        self.given.append(conversation)
        self.last = Call(provider="fake", model="fake")
        text = self.replies.pop(0) if self.replies else "done"
        if conversation is not None:
            conversation.ask(lang, transcript, snap, history, notes, private=False, values=True, cloud=True)
        try:
            yield from parse(text)
        finally:
            if conversation is not None and text:
                conversation.answered(text)


class OpaqueBrain:
    """A cloud planner whose call cannot be inspected: no exchange is attempted."""

    cloud = True
    sees_content = True
    plan = len


class Reader:
    def pump(self, seconds: float) -> None:
        pass

    def front(self) -> dict:
        return {"name": "X", "bundle_id": "x", "pid": 1}


class TalkSession(Session):
    """A session whose screen is fixed, whose place is not told and whose report is not written:
    no Mac is read and no file is touched."""

    def __init__(self, brain: TalkingBrain | OpaqueBrain, snap: Snapshot) -> None:
        self._snap = snap
        super().__init__(brain, Executor(Reader(), AllowAll(), dry_run=True), Reader(), log=lambda *_: None)

    def _read_front(self, heard: object | None) -> Snapshot:
        return self._snap

    def _where(self, snap: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, rep: Report) -> None:
        pass


def test_a_compatible_planner_gets_one_exchange_when_the_setting_is_on(monkeypatch):
    monkeypatch.setitem(F.config(), "planner_conversation", True)
    session = TalkSession(TalkingBrain([]), screen())

    assert isinstance(session._conversation(True), Conversation)


def test_no_exchange_by_default_or_when_the_setting_is_off(monkeypatch):
    session = TalkSession(TalkingBrain([]), screen())

    assert session._conversation(True) is None

    monkeypatch.setitem(F.config(), "planner_conversation", False)
    assert session._conversation(True) is None


def test_a_planner_whose_call_cannot_be_inspected_is_asked_as_before():
    session = TalkSession(OpaqueBrain(), screen())

    assert session._conversation(True) is None


def test_the_rounds_of_a_task_keep_to_one_exchange_and_one_call_each(monkeypatch):
    monkeypatch.setitem(F.config(), "planner_conversation", True)
    brain = TalkingBrain(['open_app "Notes"', "done"])
    session = TalkSession(brain, screen())

    session.handle("open notes", "en")

    assert len(brain.given) == 2
    exchange = brain.given[0]
    assert exchange is not None and exchange is brain.given[1]
    assert exchange.rounds == 2
    assert [m["role"] for m in exchange.messages] == ["system", "user", "assistant", "user", "assistant"]


def test_a_drafted_first_plan_does_not_advance_the_exchange(monkeypatch):
    monkeypatch.setitem(F.config(), "planner_conversation", True)
    brain = TalkingBrain(["done"])
    session = TalkSession(brain, screen())

    report = session.handle("open notes", "en", first_snap=screen(), first_plan=parse('open_app "Notes"'))

    assert report.finished
    assert len(brain.given) == 1
    exchange = brain.given[0]
    assert exchange is not None and exchange.rounds == 1
    assert [m["role"] for m in exchange.messages] == ["system", "user", "assistant"]
    assert "Command (the only user request)" in exchange.messages[1]["content"]
