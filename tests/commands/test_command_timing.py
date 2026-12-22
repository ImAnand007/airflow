from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from runtime import me
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.result import FAILED
from tests.support.live_fakes import Cloud, FakeExecutor, FakeSession, screen as screen

APPS = {"notes": "/Applications/Notes.app"}
VOLUME = ["key volumeup", "key volumeup"]
Start = Callable[..., LiveCommand]


@pytest.fixture
def start() -> Iterator[Start]:
    started: list[LiveCommand] = []

    def build(statuses: dict[str, str] | None = None) -> LiveCommand:
        router = Router(apps_index=lambda: APPS, apps_resolve=lambda *_, **__: None, is_folder=lambda _: True)
        executor = FakeExecutor(statuses=statuses)
        live = LiveCommand(FakeSession(), executor, router=router, log=lambda *_: None, cloud=Cloud(),
                           decide=lambda _: None, vault_factory=lambda: me.Vault(profile_data={}))
        live.deliberate = True
        started.append(live)
        return live

    yield build
    for live in started:
        live.close()


def _hear(live: LiveCommand, text: str, quiet_ms: float = 0.0) -> list[str]:
    live.update(text, "en", quiet_ms=quiet_ms, fresh=not quiet_ms)
    live.q.join()

    return live.ex.ran


def test_a_command_waits_for_a_pause_and_runs_before_the_sentence_is_closed(start: Start) -> None:
    live = start()

    assert _hear(live, "turn up the volume") == [] and _hear(live, "turn up the volume") == []
    assert _hear(live, "turn up the volume", quiet_ms=160) == VOLUME

    report = live.finish("turn up the volume", "en")

    assert live.ex.ran == VOLUME and not report.misfires and not live.cloud.calls


def test_a_command_runs_as_soon_as_the_next_step_begins(start: Start) -> None:
    live = start()
    _hear(live, "turn up the volume and open notes")

    assert _hear(live, "turn up the volume and open notes")[:2] == VOLUME
    live.finish("turn up the volume and open notes", "en")
    assert live.ex.ran == [*VOLUME, 'open_app "Notes"']


def test_what_loses_something_waits_for_the_end_of_the_sentence(start: Start) -> None:
    live = start()

    assert _hear(live, "close the tab", quiet_ms=300) == []
    live.finish("close the tab", "en")
    assert live.ex.ran == ["tab close"]


def test_more_words_after_a_command_leave_all_of_it_to_the_planner(start: Start) -> None:
    live = start()
    _hear(live, "close the tab")
    _hear(live, "close the tab")

    live.finish("close the tab about flights", "en")

    assert live.ex.ran == [] and [said for said, _ in live.cloud.calls] == ["close the tab about flights"]


def test_no_key_is_pressed_when_the_app_it_was_for_did_not_open(start: Start) -> None:
    live = start({'open_app "Notes"': FAILED})

    report = live.finish("open notes and undo", "en")

    assert live.ex.ran == ['open_app "Notes"'] and report.error


def test_an_app_that_did_not_come_to_the_front_is_not_closed_over_another(start: Start) -> None:
    live = start({'open_app "Notes"': FAILED})

    live.finish("quit notes", "en")

    assert live.ex.ran == ['open_app "Notes"']
