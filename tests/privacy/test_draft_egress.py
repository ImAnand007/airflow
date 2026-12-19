from dataclasses import replace

import pytest

from runtime import preferences
from tests.commands.test_claimcurrent import LateFuture, RecordingBrain, TEXT, make_command, wait_until
from tests.support.live_board import Watch
from tests.commands.test_textdraft_owner import TextBrain, release_draft, start_text_draft, text_command


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


def start_waiting_sight_draft(request, brain) -> tuple:
    lc, _, _, picture = make_command(request, brain)
    late = LateFuture()
    late.result_value = picture
    lc.pre_sight = late, (Watch(False), 0)
    looked = []
    lc.on_event = lambda kind, data: looked.append(data) if kind == "looked" else None
    lc.update(TEXT, "en", quiet_ms=120)
    old_draft = lc.drafter.current
    assert old_draft is not None and late.entered.wait(2)
    return lc, old_draft, late, looked


def test_a_text_draft_does_not_leave_after_the_front_becomes_private(monkeypatch, request) -> None:
    lc, brain, _ = text_command(monkeypatch, request)
    draft = start_text_draft(lc)
    lc._private_front = lambda: True

    release_draft(lc)
    assert wait_until(lambda: draft.is_closed)

    assert brain.calls == []


def test_a_text_draft_does_not_leave_after_a_private_site_is_added(monkeypatch, request, tmp_path) -> None:
    lc, brain, _ = text_command(monkeypatch, request)
    draft = start_text_draft(lc)
    preferences.save(preferences.Preferences(private_sites=("bank.example",)), str(tmp_path / "settings.json"))
    lc._front_url = lambda: "https://bank.example/account"

    release_draft(lc)
    assert wait_until(lambda: draft.is_closed)

    assert brain.calls == []


def test_a_text_draft_does_not_leave_after_the_snapshot_becomes_sensitive(monkeypatch, request) -> None:
    lc, brain, _ = text_command(monkeypatch, request)
    lc.pre_snap = replace(lc.pre_snap, texts=[])
    draft = start_text_draft(lc)
    lc.pre_snap.texts.append("Password")

    release_draft(lc)
    assert wait_until(lambda: draft.is_closed)

    assert brain.calls == []


def test_a_text_draft_does_not_leave_after_its_switch_is_turned_off(monkeypatch, request) -> None:
    lc, brain, _ = text_command(monkeypatch, request)
    draft = start_text_draft(lc)
    lc._draft_settings = lambda: {"enabled": False, "sight": False, "quiet_ms": 120, "max_calls": 3}

    release_draft(lc)
    assert wait_until(lambda: draft.is_closed)

    assert brain.calls == []


def test_a_text_draft_does_not_leave_when_the_planner_is_replaced(monkeypatch, request) -> None:
    lc, brain, cloud = text_command(monkeypatch, request)
    draft = start_text_draft(lc)
    other = TextBrain()
    cloud.brain = other

    release_draft(lc)
    assert wait_until(lambda: draft.is_closed)

    assert brain.calls == [] and other.calls == []


@pytest.mark.parametrize("change", ["private", "sight_off", "sees_content_off", "sensitive"])
def test_a_sight_draft_does_not_leave_when_it_is_no_longer_allowed(request, change) -> None:
    brain = RecordingBrain()
    lc, draft, late, looked = start_waiting_sight_draft(request, brain)
    if change == "private":
        lc._private_front = lambda: True
    elif change == "sight_off":
        lc.settings = {**lc.settings, "sight": False}
    elif change == "sees_content_off":
        brain.sees_content = False
    else:
        lc.pre_snap.texts.append("Password")

    late.release.set()
    assert wait_until(lambda: draft.is_closed)

    assert brain.calls == [] and looked == []


def test_a_sight_draft_does_not_leave_when_the_planner_is_replaced_while_waiting(request) -> None:
    brain = RecordingBrain()
    lc, draft, late, looked = start_waiting_sight_draft(request, brain)
    other = RecordingBrain()
    lc.cloud.brain = other

    late.release.set()
    assert wait_until(lambda: draft.is_closed)

    assert brain.calls == [] and other.calls == [] and looked == []


def test_a_sight_draft_does_not_leave_when_the_watch_changes_during_the_looked_notice(request) -> None:
    brain = RecordingBrain()
    lc, _, _, _ = make_command(request, brain)
    watch = lc.pre_sight[1][0]
    looked = []

    def after_looked(kind, data):
        if kind == "looked":
            looked.append(data)
            watch.changed = True

    lc.on_event = after_looked
    lc.update(TEXT, "en", quiet_ms=120)
    assert wait_until(lambda: lc.drafter.current is not None and lc.drafter.current.is_closed)

    assert looked and brain.calls == []


class ChangedScreen:
    def __init__(self, snapshot) -> None:
        self.snapshot = snapshot

    def is_enabled(self) -> bool:
        return True

    def read(self):
        return self.snapshot

    def grab(self, context) -> tuple:
        return None, None


def test_a_sight_draft_does_not_leave_when_the_screen_changes_during_the_looked_notice(request) -> None:
    brain = RecordingBrain()
    lc, _, _, _ = make_command(request, brain)
    looked = []

    def after_looked(kind, data):
        if kind == "looked":
            looked.append(data)
            lc.picture_request.screen = ChangedScreen(replace(lc.pre_snap, texts=["Password"]))

    lc.on_event = after_looked
    lc.update(TEXT, "en", quiet_ms=120)
    assert wait_until(lambda: lc.drafter.current is not None and lc.drafter.current.is_closed)

    assert looked and brain.calls == []


def test_a_sight_draft_does_not_leave_when_looking_is_revoked_during_the_looked_notice(request) -> None:
    brain = RecordingBrain()
    lc, _, _, _ = make_command(request, brain)
    screen = lc.picture_request.screen
    looked = []

    def after_looked(kind, data):
        if kind == "looked":
            looked.append(data)
            screen.consent = lambda: False

    lc.on_event = after_looked
    lc.update(TEXT, "en", quiet_ms=120)
    assert wait_until(lambda: lc.drafter.current is not None and lc.drafter.current.is_closed)

    assert looked and brain.calls == []
