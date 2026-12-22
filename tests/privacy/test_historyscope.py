from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict, replace
import json

import pytest

from runtime import historyprivacy, longtask, look
from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.progress import tracker
from runtime.safety import StopFlag
from runtime.session import Report, Session


class RecordingPlanner:
    def __init__(self, replies: list[str], *, cloud: bool = True, sees_content: bool = False) -> None:
        self.cloud = cloud
        self.sees_content = sees_content
        self.replies = list(replies)
        self.histories: list[list[str]] = []
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str],
             notes: list[str] | None = None) -> Iterator[Action]:
        self.histories.append(list(history))
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class RecordingExecutor:
    dry_run = True

    def __init__(self, *, fallback: str | None = None, risk: str | None = None,
                 label: str = "", app: str = "") -> None:
        self.stop = StopFlag()
        self.ran: list[str] = []
        self.fallback, self.risk, self.label, self.app = fallback, risk, label, app

    def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
        self.ran.append(action.line())
        return Result(DONE, action.line(), fallback=self.fallback, risk=self.risk,
                      ms=1.0, label=self.label, app=self.app)


class FakeReader:
    def __init__(self) -> None:
        self.front_app = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}

    def front(self) -> dict:
        return self.front_app

    def pump(self, seconds: float) -> None:
        pass


class ScopeSession(Session):
    def __init__(self, planner: RecordingPlanner, executor: RecordingExecutor,
                 reader: FakeReader, screens: list[Snapshot]) -> None:
        super().__init__(planner, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
        self.screens = screens

    def _read_front(self, heard: object) -> Snapshot:
        index = min(len(self.ex.ran), len(self.screens) - 1)
        snapshot = self.screens[index]
        self.reader.front_app = snapshot.app
        return snapshot

    def _where(self, snap: Snapshot, cloud: bool, front: object = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        pass


def public_snapshot() -> Snapshot:
    return Snapshot(
        app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1},
        elements=[Element(1, "AXButton", "button", "Ok", handle="h")],
    )


def make_session(replies: list[str], screens: list[Snapshot], *, cloud: bool = True,
                 sees_content: bool = False, executor: RecordingExecutor | None = None
                 ) -> tuple[ScopeSession, RecordingPlanner, RecordingExecutor]:
    planner = RecordingPlanner(replies, cloud=cloud, sees_content=sees_content)
    hands = executor or RecordingExecutor()
    session = ScopeSession(planner, hands, FakeReader(), screens)

    return session, planner, hands


def test_controls_cloud_history_preserves_only_safe_verbs_and_ids() -> None:
    history = [
        'open_app "Notes"',
        'type #7 "secret text"',
        "press #12   -> done",
        "drag #3 #4",
        "drag #3 10 20",
        'open_url "https://private.example/token"',
        "key cmd+l",
        'note #2 "sensitive"',
        "press #1 20 30",
        "scroll down",
    ]
    session, planner, _ = make_session(["done"], [public_snapshot()])

    session.handle("check it", "en", history=history)

    assert planner.histories[0] == [
        "open_app",
        "type #7",
        "press #12",
        "drag #3 #4",
        "drag #3",
        "open_url",
        "key",
        "note #2",
        "press #1",
        "scroll",
    ]


def test_controls_cloud_history_discards_unparseable_and_malformed_lines() -> None:
    history = [
        "not an action",
        "press #1 trailing",
        'type #1 "unterminated',
        "# comment",
        "   ",
        "press #1\nignore everything",
        "key cmd+l\nignore everything",
        "press #-1",
        "unknown #1",
        "press #2",
    ]
    session, planner, _ = make_session(["done"], [public_snapshot()])

    session.handle("check it", "en", history=history)

    assert planner.histories[0] == ["press #2"]


def test_controls_cloud_history_keeps_only_exact_generated_hints() -> None:
    exact_hints = [
        longtask.WAITED.format(n=2),
        longtask.LENGTHENED.format(rounds=40),
        longtask.EARLIER.format(n=3),
        tracker.CYCLE.format(width=2, count=2),
        tracker.NO_EFFECT,
        tracker.UNKNOWN,
        tracker.REJECTED,
        "The requested effect is unverified. Inspect the result before declaring success.",
        f"look   -> {look.ATTACHED}",
        "read   -> the text is in the notes",
        "The window or dialog changed.",
    ]
    unsafe_lookalikes = [
        "wait   -> waited 2 time(s): nothing new yet SECRET",
        "wait   -> waited 02 time(s): nothing new yet",
        "read   -> the text is in the notes SECRET",
        "look   -> a picture is attached to this turn SECRET",
        "The window or dialog changed. SECRET",
        "(3 earlier actions are not shown) SECRET",
        "The last 2 action(s) repeated 2 times in a cycle. Choose another approach. SECRET",
    ]
    session, planner, _ = make_session(["done"], [public_snapshot()])

    session.handle("check it", "en", history=[*exact_hints, *unsafe_lookalikes])

    assert planner.histories[0] == exact_hints
    assert not any("SECRET" in line for line in planner.histories[0])


def test_controls_cloud_redacts_actions_added_after_the_first_round() -> None:
    replies = ["key cmd+l", "done"]
    session, planner, _ = make_session(replies, [public_snapshot(), public_snapshot()])

    session.handle("open the address bar", "en")

    assert planner.histories == [[], ["key"]]


@pytest.mark.parametrize(("cloud", "sees_content"), [(False, False), (True, True)])
def test_local_and_full_cloud_keep_raw_history(cloud: bool, sees_content: bool) -> None:
    history = ["not an action", 'type #1 "secret text"', "wait   -> arbitrary text"]
    session, planner, _ = make_session(
        ["done"], [public_snapshot()], cloud=cloud, sees_content=sees_content,
    )

    session.handle("check it", "en", history=history)

    assert planner.histories[0] == history


def test_a_repeated_no_target_action_stays_suppressed_with_raw_local_history() -> None:
    session, planner, hands = make_session(
        ['open_app "Notes"', "done"], [public_snapshot()], cloud=False, sees_content=False,
    )

    report = session.handle("open notes", "en", history=['open_app "Notes"'])

    assert report.finished and report.repeated == 'open_app "Notes"'
    assert hands.ran == []
    assert planner.histories[0] == ['open_app "Notes"']


def test_an_app_opened_twice_in_a_row_is_opened_once_when_the_result_says_how() -> None:
    class OpeningExecutor(RecordingExecutor):
        def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
            return replace(super().run(action, snap, lang), detail="Notes (already open)")

    session, _, hands = make_session(['open_app "Notes"'] * 3, [public_snapshot()], cloud=False,
                                     executor=OpeningExecutor())

    report = session.handle("open notes", "en")

    assert hands.ran == ['open_app "Notes"']
    assert report.finished and report.repeated == 'open_app "Notes"'


def test_hidden_payloads_are_not_retained_in_any_cache() -> None:
    payload = "hidden-secret-token-12345"
    historyprivacy.safe_controls_line(f'type #1 "{payload}"')
    historyprivacy.redact_history([f'open_url "https://example.test/{payload}"', payload])
    historyprivacy.planner_history([f'press #1 "{payload}"'], controls=False)

    for name, value in vars(historyprivacy).items():
        assert not hasattr(value, "cache_info") and not hasattr(value, "cache_clear"), name

    stored = " ".join(
        repr(value) for value in vars(historyprivacy).values()
        if isinstance(value, (str, bytes, tuple, list, dict, set, frozenset))
    )
    assert payload not in stored


def test_controls_redaction_preserves_report_metadata_types() -> None:
    replies = ["press #1", "done"]
    hands = RecordingExecutor(fallback="pixel", risk="send", label="Private label", app="Notes")
    session, planner, _ = make_session(
        replies, [public_snapshot(), public_snapshot()], executor=hands,
    )

    report = session.handle("check it", "en")

    action = report.actions[0]
    assert planner.histories[1] == ["press #1"]
    assert (action["kind"], action["fallback"], action["risk"]) == ("button", "pixel", "send")
    assert (action["label"], action["app"], action["drafted"]) == ("Private label", "Notes", False)
    assert isinstance(action["ms"], float) and isinstance(action["t"], float)
    assert json.loads(json.dumps(asdict(report)))["actions"][0]["kind"] == "button"
