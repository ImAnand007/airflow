from __future__ import annotations

import json
from pathlib import Path

import pytest

from runtime.errors import BrainError
from runtime.fast import BRAIN
from runtime.session import Report
from tests.support.live_fakes import Cloud, make, screen as screen

SAID = "compare the two offers and write a summary"
TASK = {SAID: [(0, "task", BRAIN, None, SAID)]}


class FailingCloud(Cloud):
    """A planner session that breaks once, and does its work from then on."""

    def __init__(self, error: Exception) -> None:
        super().__init__()
        self.error: Exception | None = error

    def handle(self, *given: object, **named: object) -> Report:
        error, self.error = self.error, None
        if error is not None:
            raise error

        return super().handle(*given, **named)


@pytest.fixture(autouse=True)
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AIRFLOW_LOGS", str(tmp_path))

    return tmp_path


@pytest.mark.parametrize(("lang", "said"), [("en", "Something in Airflow failed, so I could not finish."),
                                            ("es", "Algo falló en Airflow y no pude terminar.")])
def test_a_command_that_breaks_is_told_and_the_next_one_runs(lang: str, said: str, folder: Path) -> None:
    told: list[tuple[str, dict[str, object]]] = []
    cloud = FailingCloud(TypeError("cannot unpack non-iterable NoneType object"))
    live, _, _ = make(TASK)
    live.cloud, live.on_event = cloud, lambda kind, given: told.append((kind, given))

    broken = live.finish(SAID, lang)
    ending = [told[-3], told[-1]]
    live.start()
    after = live.finish(SAID, lang)

    assert broken.error == said and ending == [("error", {"message": said}), ("state", {"value": "idle", "failed": True})]
    assert not after.error and live.held is False
    assert json.loads((folder / "failures.jsonl").read_text().splitlines()[0])["guard"] == "command"


class StoppedCloud(Cloud):
    """A planner session that breaks after the person said stop."""

    def handle(self, *given: object, **named: object) -> Report:
        self.stop.set()
        raise TypeError("cannot unpack non-iterable NoneType object")


def test_a_stop_while_a_command_breaks_is_a_stop_and_no_failure_is_told(folder: Path) -> None:
    told: list[str] = []
    live, _, _ = make(TASK)
    live.cloud = StoppedCloud()
    live.cloud.stop, live.on_event = live.ex.stop, lambda kind, given: told.append(kind)

    stopped = live.finish(SAID, "en")

    assert not stopped.error and "error" not in told and told[-1] == "state"
    assert (folder / "failures.jsonl").exists()


def test_what_the_planner_says_it_cannot_do_is_left_to_whoever_asked() -> None:
    live, _, _ = make(TASK)
    live.cloud = FailingCloud(BrainError("no account"))

    with pytest.raises(BrainError):
        live.finish(SAID, "en")
