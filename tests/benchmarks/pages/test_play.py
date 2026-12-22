import pytest

from benchmark.pages.catalog import LANGUAGES, catalog
from benchmark.pages.enums import State
from benchmark.pages.schema import Task
from benchmark.pages.scoring import parse_title
from tests.support.pages import Evaluate

type Completed = dict[tuple[str, str], dict[str, object]]

SOFTWARE_TASKS = [task for task in catalog() if task.success == {State.DONE}]
TYPED_FROM_THE_REQUEST = [task for task in SOFTWARE_TASKS if task.page != "records"]


@pytest.fixture(scope="module")
def completed(evaluate: Evaluate) -> Completed:
    rows = evaluate("TASKS.map((task) => complete(SCRIPTS[task.page], task))")
    return {(row["id"], row["language"]): row for row in rows}


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("task", catalog(), ids=lambda task: task.id)
def test_every_task_can_be_completed_through_its_controls(completed: Completed, task: Task, language: str) -> None:
    row = completed[task.id, language]

    before, after = parse_title(row["before"]), parse_title(row["after"])

    assert (before.state, before.moves, before.seconds) == (State.PLAYING, 0, 0)
    assert after.state in task.success
    assert after.moves > 0 and 0 < after.seconds < task.limit_in_seconds


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("task", SOFTWARE_TASKS, ids=lambda task: task.id)
def test_damage_after_the_work_takes_the_result_back(completed: Completed, task: Task, language: str) -> None:
    assert parse_title(completed[task.id, language]["spoiled"]).state == State.PLAYING


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("task", TYPED_FROM_THE_REQUEST, ids=lambda task: task.id)
def test_the_request_says_everything_that_has_to_be_typed(completed: Completed, task: Task, language: str) -> None:
    for typed in completed[task.id, language]["typed"]:
        assert typed in task.requests[language]


def test_a_bad_player_loses(evaluate: Evaluate) -> None:
    titles = evaluate("Object.keys(CLUMSY).map((name) => loseAt(SCRIPTS[name], name))")

    assert [parse_title(title).state for title in titles] == [State.LOST] * len(titles)


def test_the_same_address_always_gives_the_same_start(evaluate: Evaluate) -> None:
    outlines = evaluate("TASKS.map(({ page, search }) => "
                        "outlineOf(SCRIPTS[page], search) === outlineOf(SCRIPTS[page], search))")

    assert all(outlines)
