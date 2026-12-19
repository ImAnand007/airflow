from pathlib import Path

import pytest
import yaml

from benchmark import generate, tasks
from benchmark.generator.build import build
from benchmark.generator.catalog import GENERATOR_PATH
from benchmark.generator.outcomes import outcome_checks
from benchmark.generator.schema import parse_catalog


def _generate_task(directory: Path, goal_id: str, variation: dict[str, str]) -> tasks.Task:
    with open(GENERATOR_PATH, encoding="utf-8") as source:
        catalog = yaml.safe_load(source)

    goal = next(goal for goal in catalog["goals"] if goal["id"] == goal_id)
    goal["variations"] = [variation] * len(goal["variations"])
    generated = build(parse_catalog(catalog), 7, (goal_id,))
    path = directory / "tasks.yaml"
    path.write_text(generate.render(generated, 7), encoding="utf-8")

    return tasks.load(str(path))[0]


def _passes(task: tasks.Task, state: dict[str, object]) -> bool:
    return all(tasks.CHECKS[name](state, argument)[0] for name, argument in task.expect)


def test_visible_tab_code_needs_no_press(tmp_path: Path) -> None:
    """Require the matching tab, visible code and answer even without a press."""
    task = _generate_task(tmp_path, "tabs", {"tab": "Profile", "fact": "K7Q2"})
    state = {"url": "#tab=Profile", "page_text": "Code: K7Q2", "answer": "K7Q2"}

    assert _passes(task, state)
    for field in state:
        assert not _passes(task, {**state, field: ""})


@pytest.mark.parametrize("answer", ["18", "80"])
def test_row_answers_must_match_a_whole_number(tmp_path: Path, answer: str) -> None:
    """Reject another row's number containing the expected digit."""
    task = _generate_task(tmp_path, "selection", {"label": "gamma", "value": "8"})
    state = {"url": "#row=gamma", "page_text": "Selected: gamma", "done_lines": ["press #1"]}

    assert _passes(task, {**state, "answer": "It is 8."})
    assert not _passes(task, {**state, "answer": answer})


def test_counter_checks_the_whole_answer_and_final_count(tmp_path: Path) -> None:
    """Reject extra digits in the answer or the actual count."""
    task = _generate_task(tmp_path, "counter", {"count": "2"})
    state = {"url": "#count=2", "page_text": "Processed: 2", "answer": "2", "done_lines": ["press #1"]}

    assert _passes(task, state)
    assert not _passes(task, {**state, "answer": "12"})
    assert not _passes(task, {**state, "url": "#count=20", "page_text": "Processed: 20"})


@pytest.mark.parametrize("email", ["ada@example.com.invalid", "ada@exampleXcom"])
def test_form_requires_the_complete_literal_email(tmp_path: Path, email: str) -> None:
    """Match the encoded email literally through the end of the fragment."""
    task = _generate_task(tmp_path, "form", {"name": "Ada", "email": "ada@example.com"})
    state = {"url": "#name=Ada&email=ada%40example.com", "page_text": "Name: Ada | Email: ada@example.com",
             "done_lines": ['type #1 "Ada"']}

    assert _passes(task, state)
    assert not _passes(task, {**state, "url": "#name=Ada&email=" + email.replace("@", "%40"),
                              "page_text": "Name: Ada | Email: " + email})


def test_catalog_requires_fields_used_only_by_outcomes() -> None:
    """Validate even variations the seed might skip."""
    with open(GENERATOR_PATH, encoding="utf-8") as source:
        catalog = yaml.safe_load(source)
    tabs = next(goal for goal in catalog["goals"] if goal["id"] == "tabs")
    tabs["variations"].append({"tab": "Profile"})

    with pytest.raises(ValueError, match="fact"):
        parse_catalog(catalog)


def test_fixture_status_uses_the_catalog_label() -> None:
    """Use the fixture language for both spoken requests."""
    with open(GENERATOR_PATH, encoding="utf-8") as source:
        catalog = yaml.safe_load(source)
    menu = next(goal for goal in catalog["goals"] if goal["id"] == "menu")
    menu["status_labels"]["en"]["item"] = "Choice"

    goal = next(goal for goal in parse_catalog(catalog).goals if goal.id == "menu")
    checks = outcome_checks(goal, goal.variations[0])

    assert {"page_text_contains": "Choice: " + goal.variations[0]["item"]} in checks
