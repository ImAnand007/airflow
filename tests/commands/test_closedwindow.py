from __future__ import annotations

from runtime.session import Session
from tests.commands.test_session import Brain, Presses, Reader, users_app_reads


class ClosingTarget:
    """An executor whose target window is gone: the first action finds it closed, as runtime/executor.py does."""
    dry_run = False

    def __init__(self):
        from runtime.safety import StopFlag
        self.stop, self.ran = StopFlag(), []

    def run(self, action, snap, lang, wait=True):
        from runtime import target as command_target
        from runtime.executor import FAILED, Result
        self.ran.append(action.line())
        command_target.mark_closed()
        return Result(FAILED, action.line(), "its window was closed")


def test_a_closed_target_window_ends_the_session_without_reading_the_users_app(monkeypatch):
    from runtime import target as command_target
    read = users_app_reads(monkeypatch)
    brain = Brain(["press #1"] * 6)
    try:
        Session(brain, ClosingTarget(), Reader(), log=lambda *_: None,
                watch_factory=lambda: None).handle("press ok", "en")
    finally:
        command_target.clear()

    assert len(brain.calls) == 1 and len(read) == 1


class CloudBrain(Brain):
    cloud = True


class ClosesAfterActing(ClosingTarget):
    """An executor whose action works, and the target window is closed right after it."""

    def run(self, action, snap, lang, wait=True):
        from runtime import target as command_target
        from runtime.executor import DONE, Result
        self.ran.append(action.line())
        command_target.mark_closed()
        return Result(DONE, action.line())


def test_a_closed_target_window_is_the_reason_the_report_gives(monkeypatch):
    from runtime import target as command_target
    users_app_reads(monkeypatch)
    try:
        rep = Session(Brain(["press #1"] * 6), ClosingTarget(), Reader(), log=lambda *_: None,
                      watch_factory=lambda: None).handle("press ok", "en")
    finally:
        command_target.clear()

    assert rep.stopped and rep.error == "its window was closed" and not rep.finished


def test_a_window_closed_after_an_action_makes_no_further_cloud_planner_call(monkeypatch):
    from runtime import target as command_target
    users_app_reads(monkeypatch)
    brain, executor = CloudBrain(["press #1"] * 6), ClosesAfterActing()
    try:
        rep = Session(brain, executor, Reader(), log=lambda *_: None,
                      watch_factory=lambda: None).handle("press ok", "en")
    finally:
        command_target.clear()

    assert len(brain.calls) == 1 and rep.cloud_calls == 1
    assert executor.ran == ["press #1"] and rep.error == "its window was closed"


def test_a_read_that_finds_the_window_closed_is_never_given_to_the_planner(monkeypatch):
    from runtime import target as command_target
    users_app_reads(monkeypatch, close_on_read=2)
    brain = CloudBrain(["press #1"] * 6)
    try:
        rep = Session(brain, Presses(), Reader(), log=lambda *_: None,
                      watch_factory=lambda: None).handle("press ok", "en")
    finally:
        command_target.clear()

    assert len(brain.calls) == 1
    assert rep.stopped and rep.error == "its window was closed"
