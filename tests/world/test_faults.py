from __future__ import annotations

from pathlib import Path

import pytest

from runtime.result import FAILED
from runtime.snapshot import Snapshot
from runtime.world.program import BROKE

from .desk import Desk, DeskSession, Planner, learned
from .mac import Mac, perform, screen, skill

NEW_AND_CREATE = skill('press button "New"', 'press button "Create"')


@pytest.fixture(autouse=True)
def world_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path))
    monkeypatch.setenv("AIRFLOW_WORLD", "1")
    monkeypatch.setenv("AIRFLOW_WORLD_FILE", str(tmp_path / "world.yaml"))


class BlindMac(Mac):
    """A Mac that can no longer be read once a line ran."""

    def look(self) -> Snapshot:
        if 'press button "Create"' in self.ran:
            raise AttributeError("window")

        return super().look()


def test_the_steps_that_ran_before_a_read_that_broke_are_told() -> None:
    mac = BlindMac(screen('button "New"'))
    mac.on('press button "New"', (0.1, screen('button "Create"')))

    outcome = perform(mac, 'run "new"', NEW_AND_CREATE)

    assert [step.action.line() for step in outcome.steps] == mac.ran == ['press button "New"', 'press button "Create"']
    assert outcome.result.status == FAILED and BROKE in outcome.result.detail
    assert 'Already ran: press button "New"; press button "Create"' in outcome.result.detail


def test_a_line_that_finds_its_own_control_says_that_it_may_have_run() -> None:
    mac = BlindMac(screen('button "Create"'))

    outcome = perform(mac, 'press button "Create"')

    assert mac.ran and outcome.result.detail == BROKE


class DeskBlindOnce(Desk):
    """A desk whose first read after a row was added breaks."""

    has_failed = False

    def screen(self) -> Snapshot:
        if self.rows and not self.has_failed:
            self.has_failed = True
            raise AttributeError("window")

        return super().screen()


@pytest.mark.parametrize("is_cloud", [True, False])
def test_a_learned_request_whose_last_read_broke_goes_on_from_all_that_it_did(is_cloud: bool) -> None:
    learned()
    desk, planner = DeskBlindOnce(), Planner(["done"], is_cloud)

    report = DeskSession(desk, planner).handle("make a folder called Trips in Notes", "en")

    assert desk.has_failed and desk.rows == ["Trips"]
    assert any(line.startswith('press button "OK"') for line in report.executed)
