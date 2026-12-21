"""A request the rules do not fully resolve reaches the cloud planner whole, in one task."""
from __future__ import annotations

from runtime.axtree import Snapshot
from runtime.fast import BRAIN, READY, Router
from runtime.live import LiveCommand
from runtime.longtask import AutomaticTurns
from tests.support.live_fakes import Cloud, FakeExecutor, FakeRouter, FakeSession

NOTES = 'open_app "Notes"'
MAPS = 'open_app "Maps"'
TWO_CLAUSES = "open notes and copy the title"
READY_REQUEST = "open notes and open maps"
NOTE_SEARCH = "search for the best coffee and paste it here"


class RecordingCloud(FakeSession):
    """A cloud planner that keeps the automatic turn allowance each request was given."""

    def __init__(self) -> None:
        super().__init__()
        self.turns: list = []

    def handle(self, transcript, lang, t0=None, history=None, first_snap=None, forbid=(), look=False, permit=None,
               max_rounds=None, first_plan=None, sight=False, first_picture=None):
        self.turns.append(max_rounds)
        report = super().handle(transcript, lang, t0, history, first_snap, forbid, look, permit, max_rounds,
                                first_plan, sight, first_picture)
        report.finished = True
        return report


class RecordingBrain:
    def __init__(self) -> None:
        self.origin: object = "unset"

    def plan(self, *args: object, **kwargs: object):
        return iter(())


def _two_clause_table() -> dict:
    return {TWO_CLAUSES: [(0, "open", READY, NOTES, "open notes"),
                          (1, "other", BRAIN, None, "copy the title")]}


def _command(table: dict, cloud: FakeSession | None) -> tuple[LiveCommand, FakeExecutor, FakeSession]:
    session = FakeSession()
    executor = FakeExecutor()
    command = LiveCommand(session, executor, router=FakeRouter(table), log=lambda *_: None, cloud=cloud,
                          decide=lambda note: None)

    return command, executor, session


def test_a_partial_of_an_unresolved_request_fires_no_rule_clause() -> None:
    cloud = RecordingCloud()
    command, executor, _ = _command(_two_clause_table(), cloud)
    try:
        command.update(TWO_CLAUSES, "en")
        command.update(TWO_CLAUSES, "en")     # two agreeing decodes: the open clause would otherwise fire
        command.q.join()
    finally:
        command.close()

    assert executor.ran == []


def test_an_unresolved_request_is_planned_whole_with_automatic_turns() -> None:
    cloud = RecordingCloud()
    command, executor, session = _command(_two_clause_table(), cloud)
    try:
        report = command.finish(TWO_CLAUSES, "en")
    finally:
        command.close()

    assert executor.ran == []
    assert session.calls == []                            # the selector is not asked for a clause of it
    assert cloud.calls == [(TWO_CLAUSES, [])]             # the planner gets the whole request
    assert isinstance(cloud.turns[-1], AutomaticTurns) and cloud.turns[-1].initial == 16
    assert report.used_brain


def test_a_fully_reached_request_fires_by_rule_with_no_cloud_call() -> None:
    cloud = RecordingCloud()
    table = {READY_REQUEST: [(0, "open", READY, NOTES, "open notes"),
                             (1, "open", READY, MAPS, "open maps")]}
    command, executor, _ = _command(table, cloud)
    try:
        command.update(READY_REQUEST, "en")
        command.update(READY_REQUEST, "en")
        command.q.join()
        assert executor.ran == [NOTES, MAPS]              # every clause is resolved: the rules run it at once
        command.finish(READY_REQUEST, "en")
    finally:
        command.close()

    assert cloud.calls == []


def test_a_web_search_inside_a_note_app_is_planned_whole_when_part_of_a_longer_request() -> None:
    cloud = RecordingCloud()
    session, executor = FakeSession(), FakeExecutor()
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)
    command = LiveCommand(session, executor, router=router, log=lambda *_: None, cloud=cloud, decide=lambda note: None)
    try:
        command.finish(NOTE_SEARCH, "en")
    finally:
        command.close()

    assert executor.ran == []                             # nothing searches before the planner reads the origin
    assert cloud.calls == [(NOTE_SEARCH, [])]


def test_the_window_the_request_started_in_is_handed_to_the_planner_brain() -> None:
    cloud = Cloud([])
    cloud.brain = RecordingBrain()
    command, _, _ = _command({TWO_CLAUSES: [(0, "task", BRAIN, None, TWO_CLAUSES)]}, cloud)
    snapshot = Snapshot(app={"name": "Notes", "bundle_id": "com.apple.Notes"}, window="Shopping list")
    try:
        command.pre_snap = snapshot
        command.finish(TWO_CLAUSES, "en")
    finally:
        command.close()

    assert cloud.brain.origin is snapshot
