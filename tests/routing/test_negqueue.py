import threading
from collections.abc import Iterator

import pytest

from runtime import me
from runtime.actions import Action
from runtime.axtree import Snapshot
from runtime.executor import DONE, Result
from runtime.fast import READY, Router, Step
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.session import Report

NOTE_APP = 'open_app "Notes"'
OPEN_WIKIPEDIA = 'open_url "https://www.wikipedia.org"'


class FakeReader:
    def front(self) -> dict[str, str]:
        """Return a synthetic front application."""
        return {"name": "Notes", "bundle_id": "com.apple.Notes"}

    def pump(self, seconds: float) -> None:
        """Advance the fake clock without waiting."""


class GatedExecutor:
    def __init__(self) -> None:
        self.stop = StopFlag()
        self.dry_run = False
        self.ran: list[str] = []
        self.entered = threading.Event()
        self.allow = threading.Event()
        self._gate = True

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        """Record the action; hold the first so the next stays queued behind it."""
        if self._gate:
            self._gate = False
            self.entered.set()
            self.allow.wait(5.0)
        self.ran.append(action.line())
        return Result(DONE, action.line())


class FakeSession:
    def __init__(self) -> None:
        self.reader = FakeReader()
        self.brain = object()
        self.calls: list[str] = []

    def handle(self, transcript: str, lang: str, **options: object) -> Report:
        """Record planner requests."""
        self.calls.append(transcript)
        return Report(lang=lang, transcript=transcript)


@pytest.fixture
def command() -> Iterator[LiveCommand]:
    """A live command over synthetic host and planner interfaces."""
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **options: None)
    live = LiveCommand(FakeSession(), GatedExecutor(), router=router, log=lambda *_: None,
                       decide=lambda *_: None, vault_factory=lambda: me.Vault(profile_data={}))
    try:
        yield live
    finally:
        live.ex.allow.set()
        live.close()


def _two_clauses() -> list[Step]:
    """Two rule clauses of one spoken sentence, the first keeping the worker busy."""
    return [Step(0, "open", READY, NOTE_APP, "abrí Notes"),
            Step(1, "open", READY, OPEN_WIKIPEDIA, "abrí Wikipedia")]


def test_a_corrected_final_runs_the_clause_a_hold_superseded(command: LiveCommand) -> None:
    """A pending clause a negation discarded runs once when the final confirms it."""
    steps = _two_clauses()
    command._fire(steps, "es", True)
    command._fire(steps, "es", True)
    assert command.ex.entered.wait(2.0)

    command._hold_negation()
    command.ex.allow.set()
    command._fire(steps, "es", True, final=True)
    command._drain()

    assert command.ex.ran.count(NOTE_APP) == 1
    assert command.ex.ran.count(OPEN_WIKIPEDIA) == 1
    assert len(command.ex.ran) == 2


def test_a_hold_never_runs_an_already_acted_clause_twice(command: LiveCommand) -> None:
    """A clause the worker already carried out is not re-fired by the corrected final."""
    steps = _two_clauses()
    command._fire(steps, "es", True)
    command._fire(steps, "es", True)
    assert command.ex.entered.wait(2.0)
    command.ex.allow.set()
    command.q.join()

    command._hold_negation()
    command._fire(steps, "es", True, final=True)
    command._drain()

    assert command.ex.ran.count(NOTE_APP) == 1
    assert command.ex.ran.count(OPEN_WIKIPEDIA) == 1
