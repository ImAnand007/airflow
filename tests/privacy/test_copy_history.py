from __future__ import annotations

from collections.abc import Iterator

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session


class RecordingPlanner:
    cloud = False

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.histories: list[list[str]] = []
        self.last = Call()

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str]) -> Iterator[Action]:
        self.histories.append(list(history))
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class ScriptedExecutor:
    dry_run = True

    def __init__(self, copy_result: Result | None = None) -> None:
        self.stop = StopFlag()
        self.copy_result = copy_result
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
        self.ran.append(action.line())
        if action.verb == "copy" and self.copy_result is not None:
            return self.copy_result

        return Result(DONE, action.line(), "copied text" if action.verb == "copy" else "")


class Reader:
    def pump(self, seconds: float) -> None:
        pass


def screen() -> Snapshot:
    return Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1},
                    elements=[Element(1, "AXButton", "button", "Ok", handle="h")])


class RecordedSession(Session):
    def __init__(self, planner: RecordingPlanner, executor: ScriptedExecutor) -> None:
        super().__init__(planner, executor, Reader(), log=lambda *_: None, watch_factory=lambda: None)
        self.reports: list[Report] = []

    def _read_front(self, heard: object) -> Snapshot:
        return screen()

    def _where(self, snap: Snapshot, cloud: bool, front: object = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        self.reports.append(report)


def make_session(replies: list[str], copy_result: Result | None = None
                 ) -> tuple[RecordedSession, RecordingPlanner, ScriptedExecutor]:
    planner = RecordingPlanner(replies)
    executor = ScriptedExecutor(copy_result)

    return RecordedSession(planner, executor), planner, executor


class CloudPlanner(RecordingPlanner):
    cloud = True
    sees_content = True


class ControlsPlanner(CloudPlanner):
    sees_content = False


class CloudSession(RecordedSession):
    def __init__(self, planner: RecordingPlanner, executor: ScriptedExecutor, *, private: bool = False) -> None:
        super().__init__(planner, executor)
        self._private = private

    def _front_context(self, bundle_id: str | None, cloud: bool) -> FrontContext:
        return FrontContext(None, self._private)


def test_local_copy_history_omits_the_clipboard_excerpt_and_keeps_the_outcome() -> None:
    copied_text = "private clipboard excerpt 12345"
    session, planner, _ = make_session(
        ["copy\npress #1", "done"],
        Result(DONE, "copy", copied_text),
    )

    report = session.handle("copy it", "en")

    assert report.finished
    assert planner.histories == [[], ["copy   -> done", "press #1"]]
    assert copied_text not in " ".join(planner.histories[1])
    assert report.actions[0]["detail"] == copied_text


def test_local_copy_failure_keeps_the_action_status_and_reason_in_history() -> None:
    reason = "nothing was selected"
    session, planner, _ = make_session(["copy", "done"], Result(FAILED, "copy", reason))

    report = session.handle("copy it", "en")

    assert planner.histories == [[], ["copy   -> failed: nothing was selected"]]
    assert report.actions[0]["status"] == FAILED
    assert report.actions[0]["detail"] == reason


def test_local_copy_success_without_a_detail_still_reports_its_outcome() -> None:
    session, planner, _ = make_session(["copy\npress #1", "done"], Result(DONE, "copy"))

    report = session.handle("copy it", "en")

    assert report.finished
    assert planner.histories[1][0] == "copy   -> done"


def test_a_cloud_planner_is_told_what_a_copy_took_bounded_to_eighty_characters() -> None:
    excerpt = '30000 characters on the clipboard: "' + "the first words of what was copied " * 6 + '"'
    planner = CloudPlanner(["copy", "done"])
    session = CloudSession(planner, ScriptedExecutor(Result(DONE, "copy", excerpt)))

    session.handle("copy it", "en")

    assert len(excerpt) > 80
    assert planner.histories[1] == [f"copy   -> {excerpt[:80]}"]


def test_a_planner_that_does_not_see_content_is_told_only_that_something_was_copied() -> None:
    excerpt = '30000 characters on the clipboard: "the first words"'
    planner = ControlsPlanner(["copy", "done"])
    session = CloudSession(planner, ScriptedExecutor(Result(DONE, "copy", excerpt)))

    session.handle("copy it", "en")

    assert planner.histories[1] == ["copy"]


def test_a_copy_in_a_private_place_is_not_shown_to_the_planner() -> None:
    excerpt = '30 characters on the clipboard: "the private words"'
    planner = CloudPlanner(["copy", "done"])
    session = CloudSession(planner, ScriptedExecutor(Result(DONE, "copy", excerpt)), private=True)

    session.handle("copy it", "en")

    assert all("private words" not in line for history in planner.histories for line in history)
