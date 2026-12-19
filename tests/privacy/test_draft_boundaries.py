from __future__ import annotations

from concurrent.futures import Future
from dataclasses import replace
from types import SimpleNamespace

import pytest

from runtime import draftprivacy, preferences
from runtime.actions import parse_line
from runtime.axtree import Snapshot
from runtime.binding import Binding
from runtime.fast import BRAIN
from runtime.live import LiveCommand
from runtime.revision import DRAFT_CLAUSE
from runtime.session import Report
from tests.commands.test_textdraft_owner import wait_until
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.local_draft_fakes import SNAP, DraftSession, Watch, arm

TEXT = "copy the title and paste it in a new note"
PUBLIC_URL = "https://example.org/"
SAFARI = {"bundle_id": "com.apple.Safari", "name": "Safari", "pid": 1}
BROWSER_SNAPSHOT = replace(SNAP, app={**SNAP.app, **SAFARI}, binding=Binding("Notes", (), None, PUBLIC_URL))
PRIVATE_SNAPSHOT = replace(SNAP, app={**SNAP.app, "bundle_id": "com.apple.mail"})


class MissingFront:
    pass


class NonCallableFront:
    front = None


class ReturningFront:
    def __init__(self, value: object) -> None:
        self.value = value

    def front(self) -> object:
        return self.value


class RaisingFront:
    def front(self) -> dict:
        raise RuntimeError("front unavailable")


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def make_command(request: pytest.FixtureRequest, table: dict | None = None,
                 cloud: FakeSession | None = None) -> LiveCommand:
    router = FakeRouter(table or {TEXT: [(0, "other", BRAIN, None, TEXT)]})
    command = LiveCommand(FakeSession(), FakeExecutor(), router=router, log=lambda *_: None, cloud=cloud,
                          decide=lambda note: None)
    request.addfinalizer(command.close)
    return command


@pytest.mark.parametrize("reader", [
    None,
    MissingFront(),
    NonCallableFront(),
    ReturningFront(None),
    ReturningFront({}),
    ReturningFront("Safari"),
    ReturningFront({"bundle_id": 12}),
    ReturningFront({"bundle_id": "com.apple.Notes"}),
    RaisingFront(),
])
def test_a_browser_snapshot_does_not_stand_without_a_valid_matching_front(reader: object) -> None:
    assert draftprivacy.snapshot_may_stand(BROWSER_SNAPSHOT, reader) is False


def test_a_browser_snapshot_stands_with_its_browser_in_front() -> None:
    assert draftprivacy.snapshot_may_stand(BROWSER_SNAPSHOT, ReturningFront(dict(SAFARI))) is True


@pytest.mark.parametrize("snapshot, expected", [(SNAP, True), (PRIVATE_SNAPSHOT, False)])
def test_a_non_browser_snapshot_keeps_its_privacy_policy_without_a_reader_front(
        snapshot: Snapshot, expected: bool) -> None:
    assert draftprivacy.snapshot_may_stand(snapshot, None) is expected


def test_a_private_or_unreadable_browser_snapshot_never_stands() -> None:
    reader = ReturningFront(dict(SAFARI))
    private_snapshot = replace(BROWSER_SNAPSHOT, binding=Binding("Notes", (), None, "https://www.afip.gob.ar/"))
    unreadable_snapshot = replace(BROWSER_SNAPSHOT, binding=Binding("Notes"))

    assert draftprivacy.snapshot_may_stand(private_snapshot, reader) is False
    assert draftprivacy.snapshot_may_stand(unreadable_snapshot, reader) is False


def test_a_current_pre_read_stands_on_a_private_front(request: pytest.FixtureRequest) -> None:
    command = make_command(request)
    arm(command, PRIVATE_SNAPSHOT)

    assert command._pre_read_stands() is True and command._pre_read_usable() is True


@pytest.mark.parametrize("reader", [MissingFront(), NonCallableFront()])
def test_a_browser_read_ahead_fails_closed_without_a_readable_front(
        request: pytest.FixtureRequest, reader: object) -> None:
    command = make_command(request)
    command.session.reader = reader
    command.pre_snap = BROWSER_SNAPSHOT
    taken: Future = Future()
    taken.set_result(object())
    command.pre_sight = taken, (Watch(False), 1)

    assert command._seen_ahead() is None


@pytest.mark.parametrize("reader", [MissingFront(), NonCallableFront()])
def test_a_browser_draft_does_not_start_without_a_readable_front(
        request: pytest.FixtureRequest, reader: object) -> None:
    command = make_command(request, cloud=FakeSession())
    command.session.reader = reader
    command.pre_snap = BROWSER_SNAPSHOT
    command._front_url = lambda: PUBLIC_URL
    command._draft_settings = lambda: {"enabled": False, "sight": True, "quiet_ms": 120, "max_calls": 3}
    command._only_by_sight = lambda step, snapshot: True

    command._maybe_draft(TEXT, "en", 120)

    assert command.drafter.calls == 0


@pytest.mark.parametrize("front_bundle, is_reused", [(SAFARI["bundle_id"], True), ("com.apple.Notes", False)])
def test_a_browser_draft_is_reused_at_escalation_only_for_the_same_browser(
        request: pytest.FixtureRequest, front_bundle: str, is_reused: bool) -> None:
    cloud = DraftSession()
    command = make_command(request, table={TEXT: [(0, "task", BRAIN, None, TEXT)]}, cloud=cloud)
    arm(command, BROWSER_SNAPSHOT)
    command._front_url = lambda: PUBLIC_URL
    command.drafter.ask(TEXT, "en", BROWSER_SNAPSHOT, lambda: iter([parse_line("press #2")]))
    assert wait_until(lambda: command.drafter.current is not None and command.drafter.current.is_done)
    command.draft_ticket = command.revision.ticket(DRAFT_CLAUSE)
    command.session.reader.app["bundle_id"] = front_bundle
    step = SimpleNamespace(text=TEXT, intent="task", index=0)

    command._escalate(step, Report(lang="en", transcript=TEXT), "en", 0.0, [], ())

    assert cloud.planned == ([(BROWSER_SNAPSHOT, ["press #2"])] if is_reused else [])
    assert command.draft_used is is_reused
