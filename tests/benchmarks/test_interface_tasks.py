from __future__ import annotations

import os
import re

from benchmark import tasks as T
from runtime import lang as L
from runtime.actions import parse_line

EVAL_FOLDER = os.path.join(L.ROOT, "data", "eval")
INTERFACE_TASKS_PATH = os.path.join(EVAL_FOLDER, "interface_tasks.yaml")
OTHER_TASK_FILES = ("agent_tasks.yaml", "web_tasks.yaml", "background_tasks.yaml")
INTERFACE_TAG = "interface"
KINDS = ("slider", "datepicker", "combobox", "tabs", "tree", "grid", "menu", "dragdrop", "richtext", "form",
         "dialog", "canvas", "scrolling", "keyboard")
MINIMUM_TASKS_PER_KIND = 2


def _interface_tasks() -> list[T.Task]:
    return T.load(INTERFACE_TASKS_PATH)


def _kinds_of(task: T.Task) -> list[str]:
    return [tag for tag in task.tags if tag in KINDS]


def _risk_words() -> list[str]:
    """Every word the language packs mark as a final action (send, delete, pay, an account), folded."""
    words = []
    for pack in L.all_packs():
        for values in (pack.risk_labels or {}).values():
            words.extend(L.fold(str(value)) for value in values)
    return words


def _first_risky_word(text: str, words: list[str]) -> str | None:
    folded = L.fold(text)
    for word in words:
        if re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", folded):
            return word
    return None


def test_every_interface_task_has_both_languages():
    for task in _interface_tasks():
        assert set(task.say) == {"es", "en"}, task.id
        assert task.say["es"].strip() and task.say["en"].strip(), task.id


def test_every_interface_task_has_the_interface_tag_and_exactly_one_kind():
    for task in _interface_tasks():
        assert INTERFACE_TAG in task.tags, task.id
        assert len(_kinds_of(task)) == 1, f"{task.id}: {task.tags}"


def test_every_interface_task_has_at_least_one_check():
    for task in _interface_tasks():
        assert task.expect, task.id


def test_every_kind_has_at_least_two_tasks():
    counts = {kind: 0 for kind in KINDS}

    for task in _interface_tasks():
        for kind in _kinds_of(task):
            counts[kind] += 1

    assert all(count >= MINIMUM_TASKS_PER_KIND for count in counts.values()), counts


def test_interface_task_ids_do_not_collide_with_the_other_task_files():
    interface_ids = {task.id for task in _interface_tasks()}

    for name in OTHER_TASK_FILES:
        other_ids = {task.id for task in T.load(os.path.join(EVAL_FOLDER, name))}
        assert interface_ids.isdisjoint(other_ids), name


def test_no_interface_request_or_start_line_asks_for_a_risky_action():
    words = _risk_words()

    for task in _interface_tasks():
        for text in (*task.start, task.say["es"], task.say["en"]):
            hit = _first_risky_word(text, words)
            assert hit is None, f"{task.id}: {text!r} contains {hit!r}"


def test_every_interface_start_line_parses():
    for task in _interface_tasks():
        for line in task.start:
            assert parse_line(line) is not None, f"{task.id}: {line!r}"


def test_the_interface_file_lists_without_running_anything(capsys):
    code = T.main(["--file", INTERFACE_TASKS_PATH, "--list"])

    output = capsys.readouterr().out
    assert code == 0
    assert all(task.id in output for task in _interface_tasks())
