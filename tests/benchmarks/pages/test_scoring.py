from pathlib import Path

import pytest

from benchmark.pages.__main__ import main
from benchmark.pages.catalog import catalog
from benchmark.pages.enums import State
from benchmark.pages.schema import Attempt, Reading
from benchmark.pages.scoring import is_success, parse_title, read_attempts, render_table

TASKS = {task.id: task for task in catalog()}


def _attempt(agent: str, task: str = "form-1", state: State = State.DONE, seconds: float = 10) -> Attempt:
    return Attempt(agent=agent, task=task, language="en", state=state, moves=5, seconds=seconds)


@pytest.mark.parametrize("title", ["Chess | state=won moves=12 seconds=40.5",
                                   "Chess | state=won moves=12 seconds=40.5 - Google Chrome - Ana"])
def test_a_title_is_read_with_what_the_browser_adds(title: str) -> None:
    assert parse_title(title) == Reading("Chess", State.WON, 12, 40.5)


@pytest.mark.parametrize("title", ["", "Chess", "Chess | state=won", "Chess | state=finished moves=1 seconds=2"])
def test_another_title_is_refused(title: str) -> None:
    with pytest.raises(ValueError):
        parse_title(title)


@pytest.mark.parametrize(("state", "seconds", "expected"), [
    (State.DONE, 300, True), (State.DONE, 300.1, False), (State.PLAYING, 10, False), (State.WON, 10, False)])
def test_a_success_ends_in_the_asked_state_inside_the_limit(state: State, seconds: float, expected: bool) -> None:
    assert is_success(TASKS["form-1"], _attempt("one", state=state, seconds=seconds)) is expected


def test_the_table_compares_agents_by_task() -> None:
    attempts = [_attempt("one", seconds=10), _attempt("one", seconds=30),
                _attempt("one", seconds=99, state=State.PLAYING), _attempt("two", seconds=8),
                _attempt("two", task="slide-1", state=State.WON, seconds=4)]

    lines = render_table(attempts, catalog()).splitlines()

    assert lines[0] == "| task | one | two |"
    assert "| form-1 | 2/3, 20 s, 5 moves | 1/1, 8 s, 5 moves |" in lines
    assert "| slide-1 | - | 1/1, 4 s, 5 moves |" in lines
    assert "| **passed** | 2/3 | 2/2 |" in lines
    assert lines[-1] == "| **seconds, tasks that all passed (1)** | 20 | 8 |"


def test_an_agent_that_never_passes_has_no_time() -> None:
    table = render_table([_attempt("one", state=State.PLAYING)], catalog())

    assert "| form-1 | 0/1 |" in table


def test_an_unknown_task_is_refused() -> None:
    with pytest.raises(ValueError, match="nothing-1"):
        render_table([_attempt("one", task="nothing-1")], catalog())


def test_a_recorded_title_is_scored(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    results = tmp_path / "results.jsonl"
    main(["record", str(results), "--agent", "one", "--task", "slide-1", "--lang", "es",
          "--title", "Rompecabezas | state=won moves=10 seconds=31.2"])

    main(["score", str(results)])

    assert read_attempts(results) == [Attempt("one", "slide-1", "es", State.WON, 10, 31.2)]
    assert "| slide-1 | 1/1, 31.2 s, 10 moves |" in capsys.readouterr().out


@pytest.mark.parametrize("line", ['{"agent": "one"}', "[]", "not json"])
def test_a_malformed_results_file_stops_with_a_reason(tmp_path: Path, line: str) -> None:
    results = tmp_path / "results.jsonl"
    results.write_text(line, encoding="utf-8")

    with pytest.raises(SystemExit, match="benchmark.pages"):
        main(["score", str(results)])


def test_the_list_gives_every_task_to_another_program(capsys: pytest.CaptureFixture[str]) -> None:
    main(["list", "--lang", "es", "--json"])

    assert len(capsys.readouterr().out.splitlines()) == len(catalog())
