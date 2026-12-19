from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import Future

import pytest
from PIL import Image

from runtime import look, target
from runtime.actions import Action, parse_line
from runtime.axtree import Snapshot
from runtime.fast import BRAIN, Step, config
from runtime.live import LiveCommand
from tests.commands.test_textdraft_owner import release_draft, start_text_draft, text_command, wait_until
from tests.support.live_board import BoardReader, BoardScreen, Watch
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession
from tests.support.local_draft_fakes import SNAP, arm
from tests.support.vision_pixels import Pixels

TEXT = "copy the title and paste it in a new note"
SIGHT_TEXT = "press the black cross"


class SingleActionBrain:
    sees_content = True

    def __init__(self, single_action: bool = True) -> None:
        self.single_action = single_action
        self.calls: list[str] = []
        self.pictures: list[object | None] = []

    def plan(self, lang: str, transcript: str, snap: object, history: list, notes: object | None = None,
             picture: object | None = None, system: str | None = None) -> Iterator[Action]:
        self.calls.append(transcript)
        self.pictures.append(picture)
        yield parse_line("done")


class PrimingBrain:
    def __init__(self) -> None:
        self.primed: list[Snapshot] = []

    def prime(self, snapshot: Snapshot) -> None:
        self.primed.append(snapshot)


def configured_command(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
                       brain: SingleActionBrain) -> tuple[LiveCommand, FakeSession]:
    draft = {"enabled": True, "sight": True, "quiet_ms": 120, "max_calls": 3}
    monkeypatch.setitem(config(), "draft", draft)
    monkeypatch.setitem(config(), "planner_conversation", False)
    router = FakeRouter({TEXT: [(0, "task", BRAIN, None, TEXT)],
                         SIGHT_TEXT: [(0, "other", BRAIN, None, SIGHT_TEXT)]})
    router.tasks = True
    router.task_like = lambda *args: True
    local, cloud = FakeSession([]), FakeSession([])
    cloud.brain = brain
    command = LiveCommand(local, FakeExecutor(), router=router, log=lambda *args: None, cloud=cloud,
                          decide=lambda note: None)
    request.addfinalizer(command.close)
    return command, local


def armed_text_command(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
                       brain: SingleActionBrain) -> LiveCommand:
    monkeypatch.setenv("FREEFALL_LOOK", "0")
    command, _ = configured_command(monkeypatch, request, brain)
    arm(command)
    return command


def board_command(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest,
                  brain: SingleActionBrain) -> tuple[LiveCommand, Snapshot, Pixels, Watch]:
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    command, local = configured_command(monkeypatch, request, brain)
    reader, watch = BoardReader(), Watch(False)
    local.reader = reader
    local._listen = lambda snapshot, front=False: (watch, 0)
    assert target.pin_window(reader) is not None
    pixels = Pixels("Draw")
    pixels.frame = [0.0, 0.0, 1200.0, 800.0]
    pixels.image = Image.new("RGB", (1200, 800))
    screen = BoardScreen(reader, look.is_enabled, lambda: pixels)
    command.picture_request.screen = screen
    snapshot = screen.read()
    command.pre_snap = snapshot
    return command, snapshot, pixels, watch


def prepare_sight(command: LiveCommand, snapshot: Snapshot, watch: Watch) -> look.Picture:
    picture = command.picture_request.take(snapshot)
    assert picture is not None
    taken: Future = Future()
    taken.set_result(picture)
    command.pre_sight = taken, (watch, 0)
    return picture


def test_speech_start_does_not_capture_a_picture_for_a_single_action_planner(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    command, snapshot, pixels, _ = board_command(monkeypatch, request, SingleActionBrain())
    command.session.brain = PrimingBrain()
    command._read_front = lambda menus: snapshot

    command.speech_started()

    assert command.pre_sight is None
    assert pixels.grabs == 0 and command.picture_request.budget.taken == 0


def test_sight_capture_is_not_prepared_for_a_single_action_planner(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    command, snapshot, pixels, _ = board_command(monkeypatch, request, SingleActionBrain())

    assert command._see_ahead(snapshot) is None
    assert pixels.grabs == 0 and command.picture_request.budget.taken == 0


def test_a_prepared_pre_sight_picture_is_not_reused_for_a_single_action_planner(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    command = armed_text_command(monkeypatch, request, SingleActionBrain())
    taken: Future = Future()
    taken.set_result(object())
    command.pre_sight = taken, (Watch(False), 0)

    assert command._seen_ahead() is None


def test_speaking_never_asks_a_single_action_planner_for_a_draft(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    brain = SingleActionBrain()
    command = armed_text_command(monkeypatch, request, brain)

    command.update(TEXT, "en", quiet_ms=500)

    assert command.drafter.calls == 0 and command.drafter.current is None
    assert brain.calls == []


def test_draft_entry_checks_are_closed_for_a_single_action_planner(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    brain = SingleActionBrain()
    command = armed_text_command(monkeypatch, request, brain)

    assert command._can_draft() is False
    command._maybe_draft(TEXT, "en", quiet_ms=500)

    assert command.drafter.calls == 0 and brain.calls == []


def test_direct_text_draft_plan_is_empty_for_a_single_action_planner(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    brain = SingleActionBrain()
    command = armed_text_command(monkeypatch, request, brain)

    assert list(command._draft_plan(TEXT, "en", SNAP)) == []
    assert brain.calls == []


def test_direct_sight_draft_plan_does_not_claim_or_call_a_single_action_planner(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    brain = SingleActionBrain()
    command, snapshot, _, watch = board_command(monkeypatch, request, brain)
    prepare_sight(command, snapshot, watch)

    assert list(command._draft_plan(SIGHT_TEXT, "en", snapshot, by_sight=True)) == []
    assert command._pre_sight_claimed is False and brain.calls == []


@pytest.mark.parametrize("change", ["mutated", "replaced"])
def test_a_scheduled_text_draft_does_not_leave_after_its_owner_becomes_single_action(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, change: str) -> None:
    command, brain, cloud = text_command(monkeypatch, request)
    draft = start_text_draft(command)
    if change == "mutated":
        brain.single_action = True
        owner = brain
    else:
        owner = SingleActionBrain()
        cloud.brain = owner

    release_draft(command)

    assert wait_until(lambda: draft.is_closed)
    assert brain.calls == [] and owner.calls == []


def test_only_by_sight_is_false_for_a_single_action_planner(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    command, snapshot, pixels, _ = board_command(monkeypatch, request, SingleActionBrain())
    step = Step(0, "other", BRAIN, None, SIGHT_TEXT)

    assert command._only_by_sight(step, snapshot) is False
    assert pixels.grabs == 0


def test_a_planner_without_single_action_still_drafts_and_captures(
        monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    brain = SingleActionBrain(single_action=False)
    command, snapshot, pixels, _ = board_command(monkeypatch, request, brain)

    sight = command._see_ahead(snapshot)
    assert sight is not None and sight[0].result(timeout=2) is not None
    assert pixels.grabs == 1 and command._only_by_sight(Step(0, "other", BRAIN, None, SIGHT_TEXT), snapshot) is True

    text = armed_text_command(monkeypatch, request, brain)
    assert text._can_draft() is True
    text._maybe_draft(TEXT, "en", quiet_ms=500)
    assert wait_until(lambda: brain.calls == [TEXT])
