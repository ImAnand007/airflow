from __future__ import annotations

import os
import re
from itertools import chain, product
from pathlib import Path
from typing import TypedDict

import pytest
import yaml

from benchmark import generate, tasks as benchmark_tasks
from benchmark.generator.build import build
from benchmark.generator.catalog import GENERATOR_PATH, read
from benchmark.generator.schema import Catalog, PARAPHRASES_PER_GOAL, parse_catalog
from runtime import lang as language
from runtime.actions import parse_line

LOCAL_FOLDER = os.path.join(language.ROOT, "benchmark", "sight", "local")
LOCAL_PREFIX = "http://127.0.0.1:4174/local/"
SEED = 20261218
EXPECTED_FIXTURES = {"menu.html", "tabs.html", "selection.html", "slider.html", "form.html", "counter.html"}
OUTCOME_CHECKS = {"text_on_screen", "page_text_contains", "answer_contains", "answer_matches", "action_matches"}


class RawGoal(TypedDict):
    paraphrases: dict[str, list[str]]


class RawCatalog(TypedDict):
    base_url: str
    goals: list[RawGoal]


def _catalog() -> Catalog:
    return read(GENERATOR_PATH)


def _write_generated(destination: Path, seed: int = SEED, goals: str = "") -> Path:
    arguments = ["--seed", str(seed), "--out", str(destination)]
    if goals:
        arguments.extend(["--goals", goals])

    assert generate.main(arguments) == 0

    return destination


def _generated(directory: Path, goals: str = "") -> list[benchmark_tasks.Task]:
    return benchmark_tasks.load(str(_write_generated(directory / "generated.yaml", goals=goals)))


def _start_url(task: benchmark_tasks.Task) -> str:
    action = parse_line(task.start[0])

    assert action is not None and action.text

    return action.text


def _fixture_name(url: str) -> str:
    return url[len(LOCAL_PREFIX):].split("?", 1)[0]


def _fixture_body(name: str) -> str:
    with open(os.path.join(LOCAL_FOLDER, name), encoding="utf-8") as file:
        return file.read()


def _raw_catalog() -> RawCatalog:
    with open(GENERATOR_PATH, encoding="utf-8") as file:
        return yaml.safe_load(file)


def _risk_words() -> list[str]:
    words = []
    for pack in language.all_packs():
        for values in (pack.risk_labels or {}).values():
            words.extend(language.fold(str(value)) for value in values)
    return words


def test_every_goal_has_five_paraphrases_in_both_languages() -> None:
    """Require complete bilingual coverage."""
    for goal in _catalog().goals:
        assert set(goal.paraphrases) == {"es", "en"}, goal.id
        for code in ("es", "en"):
            templates = goal.paraphrases[code]
            assert len(templates) == PARAPHRASES_PER_GOAL, goal.id
            assert all(template.strip() for template in templates), goal.id


def test_every_goal_has_enough_variations_for_its_paraphrases() -> None:
    """Allow one variation per paraphrase."""
    for goal in _catalog().goals:
        assert len(goal.variations) >= PARAPHRASES_PER_GOAL, goal.id


def test_every_paraphrase_formats_with_every_variation() -> None:
    """Cover all possible seeded pairings."""
    for goal in _catalog().goals:
        templates = chain.from_iterable(goal.paraphrases.values())
        for variation, template in product(goal.variations, templates):
            assert template.format(**variation).strip(), goal.id


def test_the_generated_file_loads_as_task_yaml_with_unique_ids(tmp_path: Path) -> None:
    """Parse generated YAML through the benchmark loader."""
    tasks = _generated(tmp_path)
    ids = [task.id for task in tasks]

    assert len(tasks) == len(_catalog().goals) * PARAPHRASES_PER_GOAL
    assert len(set(ids)) == len(ids)
    for task in tasks:
        assert set(task.say) == {"es", "en"}, task.id
        assert task.say["es"].strip() and task.say["en"].strip(), task.id
        assert task.expect and task.max_seconds > 0, task.id
        assert "generated" in task.tags, task.id
        assert f"seed-{SEED}" in task.tags, task.id


def test_the_generator_is_deterministic_for_a_seed(tmp_path: Path) -> None:
    """Compare complete files across repeated and distinct seeds."""
    first = _write_generated(tmp_path / "first.yaml")
    second = _write_generated(tmp_path / "second.yaml")
    other = _write_generated(tmp_path / "other.yaml", seed=SEED + 1)

    first_body = first.read_bytes()
    assert first_body == second.read_bytes()
    assert first_body != other.read_bytes()


def test_each_goal_uses_all_five_paraphrases_in_each_language(tmp_path: Path) -> None:
    """Check the rendered requests against the catalog."""
    tasks = _generated(tmp_path)

    for goal in _catalog().goals:
        group = [task for task in tasks if task.id.startswith(f"generated-{SEED}-{goal.id}-")]
        assert len(group) == PARAPHRASES_PER_GOAL, goal.id
        for code in ("es", "en"):
            said = {task.say[code] for task in group}
            possible = {template.format(**variation) for template in goal.paraphrases[code]
                        for variation in goal.variations}
            assert len(said) == PARAPHRASES_PER_GOAL, goal.id
            assert said <= possible, goal.id


def test_every_generated_task_opens_a_local_fixture_with_a_seed(tmp_path: Path) -> None:
    """Restrict starts to seeded local pages."""
    for task in _generated(tmp_path):
        url = _start_url(task)
        name = _fixture_name(url)

        assert url.startswith(LOCAL_PREFIX), task.id
        assert "?seed=" in url, task.id
        assert name in EXPECTED_FIXTURES, task.id
        assert os.path.exists(os.path.join(LOCAL_FOLDER, name)), task.id


def test_every_generated_task_checks_the_state_and_one_visible_outcome(tmp_path: Path) -> None:
    """Require evidence beyond the URL."""
    for task in _generated(tmp_path):
        names = {name for name, _ in task.expect}

        assert names & {"url_contains", "url_matches"}, task.id
        assert names & OUTCOME_CHECKS, task.id


def test_the_slider_tasks_accept_the_target_and_refuse_a_value_ten_away(tmp_path: Path) -> None:
    """Exercise slider tolerances with synthetic URLs."""
    for task in _generated(tmp_path):
        if "-slider-" not in task.id:
            continue

        url = _start_url(task)
        target = int(re.search(r"[?&]want=(\d+)", url).group(1))
        start = int(re.search(r"[?&]start=(\d+)", url).group(1))
        pattern = next(arg for name, arg in task.expect if name == "url_matches")

        assert abs(start - target) > 3, task.id
        check = benchmark_tasks.CHECKS["url_matches"]
        assert check({"url": f"{url}#value={target}"}, pattern) == (True, "")
        assert check({"url": f"{url}#value={(target + 10) % 101}"}, pattern)[0] is False


def test_the_counter_tasks_allow_time_for_every_delayed_press(tmp_path: Path) -> None:
    """Budget for each processing delay in the request."""
    for task in _generated(tmp_path):
        if "-counter-" not in task.id:
            continue

        count = int(re.findall(r"\d+", task.say["en"])[0])

        assert count >= 2, task.id
        assert task.max_seconds >= 1.2 * count, task.id


def test_no_generated_request_asks_for_a_risky_final_action(tmp_path: Path) -> None:
    """Screen requests against both language packs."""
    words = _risk_words()

    for task in _generated(tmp_path):
        for text in (task.say["es"], task.say["en"]):
            folded = language.fold(text)
            hits = [word for word in words if re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", folded)]
            assert hits == [], f"{task.id}: {text!r} contains {hits!r}"


def test_the_goal_filter_writes_only_the_goal_asked_for(tmp_path: Path) -> None:
    """Keep unrelated goals out of filtered files."""
    tasks = _generated(tmp_path, goals="counter")

    assert len(tasks) == PARAPHRASES_PER_GOAL
    assert all("-counter-" in task.id for task in tasks)


def test_an_unknown_goal_is_refused() -> None:
    """Reject unsupported goal filters."""
    with pytest.raises(ValueError, match="unknown goal"):
        build(_catalog(), SEED, ("missing",))


def test_validation_refuses_a_goal_with_four_paraphrases() -> None:
    """Reject incomplete language coverage."""
    raw = _raw_catalog()
    raw["goals"][0]["paraphrases"]["es"].pop()

    with pytest.raises(ValueError, match="5 paraphrases"):
        parse_catalog(raw)


def test_validation_refuses_a_remote_base_url() -> None:
    """Keep fixtures on loopback."""
    raw = _raw_catalog()
    raw["base_url"] = "https://example.com/local"

    with pytest.raises(ValueError, match="127.0.0.1"):
        parse_catalog(raw)


def test_validation_refuses_a_placeholder_missing_from_a_variation() -> None:
    """Reject unresolved request fields before generation."""
    raw = _raw_catalog()
    raw["goals"][0]["paraphrases"]["es"][0] = "abrí el menú {missing} y elegí {item}"

    with pytest.raises(ValueError, match="missing"):
        parse_catalog(raw)


def test_seed_appears_in_file_and_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Expose the seed alongside the task count."""
    path = _write_generated(tmp_path / "seed.yaml", seed=7)

    captured = capsys.readouterr()
    report = captured.out + captured.err
    body = path.read_text(encoding="utf-8")

    assert "seed: 7" in report
    assert "tasks: 30" in report
    assert "# seed: 7" in body


def test_the_local_fixture_folder_covers_the_required_controls() -> None:
    """Require a page for every control family."""
    names = {name for name in os.listdir(LOCAL_FOLDER) if name.endswith(".html")}

    assert names == EXPECTED_FIXTURES


def test_every_local_fixture_reports_through_its_hash_and_its_title() -> None:
    """Check the two fixture reporting channels."""
    for name in EXPECTED_FIXTURES:
        body = _fixture_body(name)
        assert "history.replaceState" in body, name
        assert "document.title" in body, name


def test_no_local_fixture_loads_anything_from_outside() -> None:
    """Keep the pages self-contained."""
    for name in EXPECTED_FIXTURES:
        body = _fixture_body(name)
        assert "http://" not in body, name
        assert "https://" not in body, name
        assert "src=" not in body, name
        assert "href=" not in body, name


def test_the_counter_fixture_disables_its_button_for_1200_milliseconds() -> None:
    """Check the delayed counter contract without opening a browser."""
    body = _fixture_body("counter.html")

    assert "1200" in body
    assert "button.disabled = true" in body
    assert "button.disabled = false" in body
    assert "count = count + 1" in body
