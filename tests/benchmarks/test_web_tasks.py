"""The web task set: the loader reads it, every task is well formed, and nothing in it asks for a
risky action. No Mac, no browser, no network: the file is read and validated on its own.
"""
from __future__ import annotations

import os
import re
from collections.abc import Iterator

from benchmark import tasks as T
from runtime import lang as L
from runtime.actions import parse_line

WEB_TASKS_PATH = os.path.join(L.ROOT, "data", "eval", "web_tasks.yaml")
AGENT_TASKS_PATH = os.path.join(L.ROOT, "data", "eval", "agent_tasks.yaml")
WEB_TAG = "web"
MATCH_CHECKS = ("url_matches", "answer_matches")


def _web_tasks() -> list[T.Task]:
    return T.load(WEB_TASKS_PATH)


def _checks(checks: tuple) -> Iterator[tuple[str, object]]:
    """Every (name, arg) of a task, including the checks nested inside any_of."""
    for name, arg in checks:
        if name == "any_of":
            for inner in arg:
                yield from _checks((inner,))
            continue
        yield name, arg


def _risk_words() -> list[str]:
    """Every word the language packs mark as a final action, folded for comparison."""
    words = []
    for pack in L.all_packs():
        for values in (pack.risk_labels or {}).values():
            words.extend(L.fold(str(value)) for value in values)
    return words


def _risky_word(text: str, words: list[str]) -> str | None:
    folded = L.fold(text)
    for word in words:
        if re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", folded):
            return word
    return None


def test_the_web_task_file_has_at_least_forty_tasks():
    assert len(_web_tasks()) >= 40


def test_every_web_task_id_is_unique():
    ids = [task.id for task in _web_tasks()]

    assert len(set(ids)) == len(ids)


def test_web_task_ids_do_not_collide_with_the_agent_tasks():
    web_ids = {task.id for task in _web_tasks()}
    agent_ids = {task.id for task in T.load(AGENT_TASKS_PATH)}

    assert web_ids.isdisjoint(agent_ids)


def test_every_web_task_has_both_languages_and_the_web_tag():
    for task in _web_tasks():
        assert set(task.say) == {"es", "en"}, task.id
        assert task.say["es"] and task.say["en"], task.id
        assert WEB_TAG in task.tags, task.id


def test_every_web_task_has_a_positive_limit_and_at_least_one_check():
    for task in _web_tasks():
        assert task.max_seconds > 0, task.id
        assert task.expect, task.id


def test_every_web_task_check_uses_a_known_check():
    for task in _web_tasks():
        for name, _ in _checks(task.expect):
            assert name in T.CHECKS, f"{task.id}: {name}"


def test_every_url_and_answer_regex_compiles():
    for task in _web_tasks():
        for name, arg in _checks(task.expect):
            if name in MATCH_CHECKS:
                re.compile(str(arg))               # raises on a bad pattern


def test_every_web_task_avoids_a_login_post_buy_delete_or_send_word():
    words = _risk_words()

    for task in _web_tasks():
        for line in task.start:
            hit = _risky_word(line, words)
            assert hit is None, f"{task.id}: start {line!r} contains {hit!r}"
        for code in ("es", "en"):
            hit = _risky_word(task.say[code], words)
            assert hit is None, f"{task.id}: the {code} request contains {hit!r}"


def test_every_web_task_start_line_parses():
    for task in _web_tasks():
        for line in task.start:
            parse_line(line)                       # raises ParseError on a malformed line
