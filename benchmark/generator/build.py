from __future__ import annotations

import hashlib
import random

from benchmark.generator.outcomes import fixture_query, outcome_checks
from benchmark.generator.schema import Catalog, Goal, LANGUAGE_CODES, PARAPHRASES_PER_GOAL


def build(catalog: Catalog, seed: int, goal_ids: tuple[str, ...] = ()) -> list[dict[str, object]]:
    """Build one task per paraphrase for every selected goal."""
    _validate_seed(seed)
    goals = _selected_goals(catalog.goals, goal_ids)

    tasks = []
    for goal in goals:
        tasks.extend(_goal_tasks(catalog.base_url, goal, seed))

    _reject_duplicate_task_ids(tasks)

    return tasks


def _validate_seed(seed: int) -> None:
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be a non-negative integer")


def _selected_goals(goals: tuple[Goal, ...], goal_ids: tuple[str, ...]) -> list[Goal]:
    if not goal_ids:
        return list(goals)

    known = {goal.id for goal in goals}
    unknown = [goal_id for goal_id in goal_ids if goal_id not in known]
    if unknown:
        raise ValueError(f"unknown goal {unknown[0]!r}; choose from {sorted(known)!r}")

    wanted = set(goal_ids)
    return [goal for goal in goals if goal.id in wanted]


def _goal_tasks(base_url: str, goal: Goal, seed: int) -> list[dict[str, object]]:
    variations = _shuffled_variations(goal, seed)

    tasks = []
    for index in range(PARAPHRASES_PER_GOAL):
        tasks.append(_task(base_url, goal, variations[index], seed, index))

    return tasks


def _shuffled_variations(goal: Goal, seed: int) -> list[dict[str, str]]:
    variations = list(goal.variations)
    random.Random(_number_for(f"{seed}:{goal.id}")).shuffle(variations)

    return variations


def _task(base_url: str, goal: Goal, variation: dict[str, str], seed: int,
          index: int) -> dict[str, object]:
    page_seed = _number_for(f"{seed}:{goal.id}:{index}")
    say = {code: goal.paraphrases[code][index].format(**variation) for code in LANGUAGE_CODES}
    query = fixture_query(goal.id, variation, page_seed)

    return {
        "id": f"generated-{seed}-{goal.id}-{index + 1:02d}",
        "say": say,
        "start": [f'open_url "{base_url}/{goal.fixture}?{query}"'],
        "expect": outcome_checks(goal, variation),
        "max_seconds": goal.max_seconds,
        "tags": [*goal.tags, f"seed-{seed}"],
    }


def _number_for(text: str) -> int:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % 1_000_000_000


def _reject_duplicate_task_ids(tasks: list[dict[str, object]]) -> None:
    ids = [str(task["id"]) for task in tasks]
    if len(set(ids)) != len(ids):
        raise ValueError("the generator produced the same task id twice")
