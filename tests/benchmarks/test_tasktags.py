"""The tags of the shipped task file that ask for a turn-based exchange or for drawing on a canvas,
so a later edit cannot drop one of the flows the benchmark measures.
"""
from __future__ import annotations

import os

from benchmark import tasks as T
from runtime import lang as L

TASKS_PATH = os.path.join(L.ROOT, "data", "eval", "agent_tasks.yaml")


def _tagged(tag: str) -> list[T.Task]:
    return [task for task in T.load(TASKS_PATH) if tag in task.tags]


def test_the_shipped_task_file_has_at_least_three_turn_based_tasks():
    turns = _tagged("turns")

    assert len(turns) >= 3
    assert all(task.start for task in turns)


def test_the_shipped_task_file_has_at_least_two_drawing_tasks():
    draws = _tagged("draw")

    assert len(draws) >= 2
    assert all(task.start for task in draws)
