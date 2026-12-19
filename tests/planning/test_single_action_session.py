from __future__ import annotations

from collections.abc import Iterator

import runtime.fast as F
from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.executor import DONE, REFUSED, Result
from runtime.planner import BrainError, Call
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session


class FakeConversation(Conversation):
    def __init__(self) -> None:
        super().__init__("SYS")
        self.resets = 0

    def reset(self) -> None:
        self.resets += 1
        super().reset()


class RecordingExecutor:
    def __init__(self, *, dry_run: bool = False, status: str = DONE, stop_after: bool = False) -> None:
        self.stop = StopFlag()
        self.dry_run = dry_run
        self.status = status
        self.stop_after = stop_after
        self.lines: list[str] = []

    def run(self, action: Action, snapshot: Snapshot, lang: str) -> Result:
        self.lines.append(action.line())
        if self.stop_after:
            self.stop.set()
        return Result(self.status, action.line())


class SingleActionPlanner:
    cloud = True
    single_action = True

    def __init__(self, replies: list[str], error: Exception | None = None) -> None:
        self.replies = iter(replies)
        self.error = error
        self.created: list[FakeConversation] = []
        self.snapshots: list[Snapshot | None] = []
        self.histories: list[list[str]] = []
        self.conversations: list[FakeConversation | None] = []
        self.last = Call()

    def new_conversation(self) -> FakeConversation:
        conversation = FakeConversation()
        self.created.append(conversation)
        return conversation

    def plan(self, lang: str, transcript: str, snapshot: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: FakeConversation | None = None) -> Iterator[Action]:
        self.snapshots.append(snapshot)
        self.histories.append(list(history))
        self.conversations.append(conversation)
        if self.error is not None:
            raise self.error
        self.last = Call(provider="fake", model="fake")
        actions = parse(next(self.replies, "done"))
        if actions:
            yield actions[0]


class SingleSession(Session):
    def __init__(self, planner: SingleActionPlanner, screens: list[Snapshot], *,
                 executor: RecordingExecutor | None = None, max_rounds: int = 6) -> None:
        self.screens = screens
        executor = executor or RecordingExecutor(dry_run=True)
        super().__init__(planner, executor, self, max_rounds=max_rounds, settle_s=0.0,
                         log=lambda *_: None, watch_factory=lambda: None)

    def pump(self, seconds: float) -> None:
        return None

    def front(self) -> dict[str, object]:
        return {"name": "X", "bundle_id": "test", "pid": 1}

    def _read_front(self, heard: object | None) -> Snapshot:
        return self.screens[min(len(self.ex.lines), len(self.screens) - 1)]

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _where(self, snapshot: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        self.report = report


class PrivateSession(SingleSession):
    def _front_context(self, bundle_id: str | None, cloud: bool) -> FrontContext:
        return FrontContext(None, True)


def screen(*texts: str, elements: list[Element] | None = None) -> Snapshot:
    return Snapshot(app={"name": "X", "bundle_id": "test", "pid": 1}, window="W",
                    texts=list(texts), elements=list(elements or []))


def test_factory_conversation_is_used_even_when_planner_conversation_is_disabled(monkeypatch) -> None:
    monkeypatch.setitem(F.config(), "planner_conversation", False)
    planner = SingleActionPlanner(["done"])
    session = SingleSession(planner, [screen("Start")])

    report = session.handle("finish", "en")

    assert report.finished
    assert planner.conversations == [planner.created[0]]
    assert isinstance(planner.conversations[0], FakeConversation)
    assert planner.created[0].resets == 1


def test_factory_conversation_resets_when_planning_fails() -> None:
    planner = SingleActionPlanner([], BrainError("planner down"))
    session = SingleSession(planner, [screen("Start")])

    report = session.handle("finish", "en")

    assert report.error == "planner down"
    assert planner.created[0].resets == 1


def test_single_action_type_replans_on_a_fresh_snapshot() -> None:
    before, after = screen("Before"), screen("After")
    planner = SingleActionPlanner(['type "hello"', "done"])
    session = SingleSession(planner, [before, after])

    report = session.handle("write hello", "en")

    assert report.finished
    assert session.ex.lines == ['type "hello"']
    assert planner.snapshots[0] is before and planner.snapshots[1] is after
    assert planner.histories[1] == ['type "hello"']
    assert planner.conversations[0] is planner.conversations[1] is planner.created[0]
    assert planner.created[0].resets == 1


def test_single_action_copy_page_replans_on_a_fresh_snapshot() -> None:
    before, after = screen("Before"), screen("After")
    planner = SingleActionPlanner(["copy_page", "done"])
    session = SingleSession(planner, [before, after])

    report = session.handle("copy the page", "en")

    assert report.finished
    assert session.ex.lines == ["copy_page"]
    assert planner.snapshots[0] is before and planner.snapshots[1] is after


def test_single_action_press_replans_without_running_twice() -> None:
    button = Element(1, "AXButton", "button", "Add", handle="h")
    before, after = screen("Before", elements=[button]), screen("After", elements=[button])
    planner = SingleActionPlanner(["press #1", "done"])
    session = SingleSession(planner, [before, after])

    report = session.handle("press add", "en")

    assert report.finished
    assert session.ex.lines == ["press #1"]
    assert planner.snapshots[0] is before and planner.snapshots[1] is after


def test_a_single_answer_terminates_after_proof_checks() -> None:
    snapshot = screen("Price: $20", "Stock: 5")
    planner = SingleActionPlanner(['answer "The price is $20. Stock is 99."'])
    session = SingleSession(planner, [snapshot])

    report = session.handle("What is visible here?", "en", first_snap=snapshot)

    assert report.finished
    assert "$20" in report.answer and "99" not in report.answer
    assert session.ex.lines == []
    assert len(planner.snapshots) == 1


def test_single_done_ends_without_another_planner_round() -> None:
    planner = SingleActionPlanner(["done"])
    session = SingleSession(planner, [screen("Start")])

    report = session.handle("finish", "en")

    assert report.finished
    assert len(planner.snapshots) == 1


def test_single_action_replanning_stops_at_the_round_budget() -> None:
    planner = SingleActionPlanner(['type "one"', 'type "two"', "done"])
    session = SingleSession(planner, [screen("One"), screen("Two"), screen("Done")], max_rounds=2)

    report = session.handle("write two words", "en")

    assert not report.finished
    assert session.ex.lines == ['type "one"', 'type "two"']
    assert len(planner.snapshots) == 2


def test_single_action_replanning_stops_after_the_stop_flag() -> None:
    planner = SingleActionPlanner(['type "one"', "done"])
    session = SingleSession(planner, [screen("Start"), screen("After")],
                            executor=RecordingExecutor(dry_run=True, stop_after=True))

    report = session.handle("write", "en")

    assert report.stopped
    assert session.ex.lines == ['type "one"']
    assert len(planner.snapshots) == 1


def test_single_action_does_not_replan_after_a_refused_action() -> None:
    planner = SingleActionPlanner(['type "secret"', "done"])
    session = SingleSession(planner, [screen("Start")],
                            executor=RecordingExecutor(dry_run=True, status=REFUSED))

    report = session.handle("type secret", "en")

    assert report.refused
    assert session.ex.lines == ['type "secret"']
    assert len(planner.snapshots) == 1


def test_a_verified_single_action_goal_stops_without_another_call() -> None:
    button = Element(1, "AXButton", "button", "Add", handle="h")
    before = screen("Counter: 1", elements=[button])
    after = screen("Counter: 2", elements=[button])
    planner = SingleActionPlanner(["press #1"])
    session = SingleSession(planner, [before, after], executor=RecordingExecutor())

    report = session.handle("Press until the counter says 2", "en")

    assert report.finished
    assert session.ex.lines == ["press #1"]
    assert len(planner.snapshots) == 1


def test_a_private_screen_resets_the_factory_conversation_and_hides_its_content() -> None:
    planner = SingleActionPlanner(["done"])
    session = PrivateSession(planner, [screen("Secret")])

    report = session.handle("check the screen", "en")

    assert report.finished
    assert planner.snapshots[0] is not None and planner.snapshots[0].texts == []
    assert planner.created[0].resets == 2
