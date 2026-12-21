"""The `follow` request of a task: a second request said after the first one ends.

No Mac, no model, no network: `run_task` is pure over the fake host's snapshot, so a fake host
and a fake agent stand in and every step is observed.
"""
from __future__ import annotations

import os
import time

import pytest

from benchmark import tasks as T
from runtime import lang as L

STATE = {"url": "https://example.com", "sandbox": "/tmp/che-follow"}

VALID_FOLLOW = """
- id: two
  say: {es: "abrí", en: "open"}
  follow: {es: "ahora bajá", en: "now scroll down"}
  start: ['open_url "https://example.com"']
  expect:
    - url_contains: "example.com"
  max_seconds: 30
  tags: [follow]
"""


def _write(tmp_path, body: str) -> str:
    path = tmp_path / "tasks.yaml"
    path.write_text(body, encoding="utf-8")
    return str(path)


def _task(**overrides) -> T.Task:
    fields = dict(id="t", say={"es": "hola", "en": "hi"}, start=(), expect=(), max_seconds=5.0,
                  tags=("follow",))
    fields.update(overrides)
    return T.Task(**fields)


class FakeHost:
    def __init__(self, state: dict | None = None) -> None:
        self.state_ = dict(state or STATE)
        self.lines: list[str] = []
        self.tidied = 0

    def run_line(self, line: str) -> None:
        self.lines.append(line)

    def state(self) -> dict:
        return {**self.state_, "seen_text": []}

    def tidy(self) -> None:
        self.tidied += 1

    def stop(self) -> None:
        return None


def _sequence_agent(*results: dict):
    def call(request: str, lang: str) -> dict:
        call.calls.append((request, lang))
        return results[min(len(call.calls) - 1, len(results) - 1)]
    call.calls = []
    return call


# --- loading ---------------------------------------------------------------------------------


def test_load_reads_the_follow_up_request_of_a_task(tmp_path):
    (task,) = T.load(_write(tmp_path, VALID_FOLLOW))

    assert task.follow == {"es": "ahora bajá", "en": "now scroll down"}


def test_load_refuses_a_follow_up_missing_a_language(tmp_path):
    body = VALID_FOLLOW.replace('follow: {es: "ahora bajá", en: "now scroll down"}', 'follow: {es: "ahora"}')

    with pytest.raises(ValueError, match="two.*follow must give the request in"):
        T.load(_write(tmp_path, body))


def test_load_refuses_a_follow_up_that_is_not_a_mapping(tmp_path):
    body = VALID_FOLLOW.replace('follow: {es: "ahora bajá", en: "now scroll down"}', 'follow: "ahora"')

    with pytest.raises(ValueError, match="follow must give the request in"):
        T.load(_write(tmp_path, body))


# --- running ---------------------------------------------------------------------------------


def test_the_follow_up_runs_after_the_first_request_and_the_end_state_is_checked():
    host = FakeHost({"url": "https://example.org", "sandbox": "/tmp/sbox"})
    task = _task(say={"es": "abrí", "en": "open"}, follow={"es": "andá a {sandbox}", "en": "go"},
                 expect=(("url_contains", "example.org"),))
    agent = _sequence_agent({"steps": 1, "error": ""}, {"steps": 2, "error": ""})

    result = T.run_task(task, "es", agent, host)

    assert result.ok is True
    assert agent.calls == [("abrí", "es"), ("andá a /tmp/sbox", "es")]
    assert result.steps == 3                      # the totals of both requests


def test_the_follow_up_totals_the_seconds_steps_and_cloud_calls_of_both():
    host = FakeHost()
    task = _task(follow={"es": "ahora", "en": "now"}, expect=(("url_contains", "example.com"),))
    agent = _sequence_agent({"steps": 3, "cloud_calls": 1, "seconds": 2.0, "cost_usd": 0.001, "error": ""},
                            {"steps": 4, "cloud_calls": 2, "seconds": 3.0, "cost_usd": 0.002, "error": ""})

    result = T.run_task(task, "es", agent, host)

    assert (result.steps, result.cloud_calls, result.seconds) == (7, 3, 5.0)


def test_a_timed_out_follow_up_keeps_the_first_requests_numbers():
    host = FakeHost()
    task = _task(follow={"es": "ahora", "en": "now"}, max_seconds=0.05, expect=(("url_contains", "example.com"),))
    first = {"steps": 3, "cloud_calls": 1, "seconds": 2.0, "error": ""}

    def agent(request: str, lang: str) -> dict:
        agent.calls.append(request)
        if len(agent.calls) == 1:
            return first
        time.sleep(0.5)
        return {"error": ""}
    agent.calls: list[str] = []

    result = T.run_task(task, "es", agent, host)

    assert result.reason == "timeout"
    assert (result.steps, result.cloud_calls, result.seconds) == (3, 1, 2.0)


def test_a_follow_up_is_not_run_when_the_first_request_failed():
    host = FakeHost()
    task = _task(follow={"es": "ahora", "en": "now"}, expect=(("url_contains", "example.com"),))
    agent = _sequence_agent({"error": "could not plan"})

    result = T.run_task(task, "es", agent, host)

    assert result.ok is False and result.reason == "could not plan"
    assert agent.calls == [("hola", "es")]


def test_a_task_without_a_follow_up_asks_once():
    host = FakeHost()
    agent = _sequence_agent({"error": ""})

    T.run_task(_task(expect=(("url_contains", "example.com"),)), "es", agent, host)

    assert agent.calls == [("hola", "es")]


def test_the_shipped_follow_tasks_give_both_languages_and_the_follow_tag():
    tasks = T.load(os.path.join(L.ROOT, "data", "eval", "agent_tasks.yaml"))
    followed = [task for task in tasks if task.follow]

    assert len(followed) >= 2
    assert all(set(task.follow) == {"es", "en"} for task in followed)
    assert all("follow" in task.tags for task in followed)


def test_the_shipped_follow_tasks_stage_the_page_or_app_before_the_first_request():
    tasks = T.load(os.path.join(L.ROOT, "data", "eval", "agent_tasks.yaml"))
    followed = [task for task in tasks if task.follow]

    assert followed
    assert all(task.start for task in followed)
