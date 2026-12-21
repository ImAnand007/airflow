"""The task-mode runner and its checks, with no Mac, no model and no network.

`run_task` and every check are pure over a `state` snapshot, so a fake host stands in for the Mac:
its `state()` returns the dict the checks read, `run_line` records the starting lines, and `tidy`
counts how often the runner cleaned up. The real agent and host (which launch apps and open pages)
are never built here: they are the integrator's seams.
"""
from __future__ import annotations

import os
import time

import pytest

from benchmark import tasks as T
from runtime import lang as L

STATE = {
    "url": "https://en.wikipedia.org/wiki/Ada_Lovelace",
    "title": "Ada Lovelace - Wikipedia",
    "front_app": "com.apple.Safari",
    "labels": ["Ada Lovelace", "Programación"],
    "page_text": "Ada Lovelace was an English mathematician.",
    "clipboard": "copied text",
    "sandbox": "/tmp/che-taskbench",
    "answer": "She was born in 1815",
    "steps": 4,
}


def _check(name: str, arg, state: dict | None = None):
    return T.CHECKS[name](dict(state or STATE), arg)


# --- every check, true and false ------------------------------------------------------------


def test_url_contains():
    assert _check("url_contains", "Ada_Lovelace") == (True, "")
    ok, why = _check("url_contains", "Bariloche")
    assert ok is False and "does not contain" in why


def test_url_matches_is_a_case_insensitive_regex():
    assert _check("url_matches", r"wikipedia\.org/wiki/\w+") == (True, "")
    assert _check("url_matches", r"WIKIPEDIA\.ORG") == (True, "")
    assert _check("url_matches", r"youtube\.com")[0] is False


def test_title_contains_folds_case_and_accents():
    assert _check("title_contains", "ada lovelace") == (True, "")
    assert _check("title_contains", "Bariloche")[0] is False


def test_front_app_matches_a_name_a_bundle_id_or_a_list():
    assert _check("front_app", "Safari") == (True, "")
    assert _check("front_app", "com.apple.Safari") == (True, "")
    assert _check("front_app", ["Notes", "Safari"]) == (True, "")
    assert _check("front_app", "Notes")[0] is False


def test_front_app_resolves_a_name_to_its_bundle_id():
    state = {"front_app": "com.apple.systempreferences"}
    assert _check("front_app", "System Settings", state) == (True, "")
    assert _check("front_app", "Calendar", state)[0] is False


def test_text_on_screen_is_accent_and_case_insensitive():
    assert _check("text_on_screen", "programacion") == (True, "")
    assert _check("text_on_screen", "mathematician")[0] is False


def test_text_not_on_screen():
    assert _check("text_not_on_screen", "mathematician") == (True, "")
    ok, why = _check("text_not_on_screen", "Ada Lovelace")
    assert ok is False and "still on screen" in why


def test_page_text_contains():
    assert _check("page_text_contains", "English mathematician") == (True, "")
    assert _check("page_text_contains", "physicist")[0] is False


def test_clipboard_contains():
    assert _check("clipboard_contains", "copied") == (True, "")
    assert _check("clipboard_contains", "other")[0] is False


def test_file_contains_and_file_exists(tmp_path):
    path = tmp_path / "note.txt"
    path.write_text("task mode ok\n", encoding="utf-8")
    state = {**STATE, "sandbox": str(tmp_path)}
    assert _check("file_contains", {"path": "{sandbox}/note.txt", "text": "TASK MODE"}, state) == (True, "")
    assert _check("file_contains", {"path": "{sandbox}/note.txt", "text": "nope"}, state)[0] is False
    assert _check("file_contains", {"path": "{sandbox}/missing.txt", "text": "x"}, state)[0] is False
    assert _check("file_exists", "{sandbox}/note.txt", state) == (True, "")
    ok, why = _check("file_exists", "{sandbox}/missing.txt", state)
    assert ok is False and "does not exist" in why


def test_answer_contains_and_matches():
    assert _check("answer_contains", "1815") == (True, "")
    assert _check("answer_contains", "1900")[0] is False
    assert _check("answer_matches", r"18\d\d") == (True, "")
    assert _check("answer_matches", r"19\d\d")[0] is False


def test_steps_at_most():
    assert _check("steps_at_most", 4) == (True, "")
    ok, why = _check("steps_at_most", 3)
    assert ok is False and "more than 3" in why


def test_action_matches_reads_the_lines_the_agent_carried_out():
    state = {**STATE, "done_lines": ['key r', 'drag #1 300 200 600 400', 'type "Hola"']}

    assert _check("action_matches", r"^drag #\d+ (\d+) (\d+) (?!\1 \2$)\d+ \d+$", state) == (True, "")
    assert _check("action_matches", r'^type (#\d+ )?"hola"$', state) == (True, "")
    ok, why = _check("action_matches", r"^drag #\d+ (\d+) (\d+) \1 \2$", state)
    assert ok is False and "carried out" in why


def test_action_matches_fails_when_the_agent_carried_out_nothing():
    assert _check("action_matches", r"^drag ")[0] is False


def test_seen_text_reads_what_the_host_saw_and_where_it_sits():
    state = {**STATE, "seen_text": [("Hola", [100.0, 100.0, 80.0, 30.0]), ("Chau", [400.0, 100.0, 80.0, 30.0])]}

    assert _check("seen_text", {"has": ["hola"]}, state) == (True, "")
    assert _check("seen_text", {"right_of": ["chau", "hola"]}, state) == (True, "")
    ok, why = _check("seen_text", {"has": ["Editor"]}, state)
    assert ok is False and why == "nothing on the screen says 'Editor'"


def test_any_of_passes_on_the_first_alternative_that_holds():
    arg = (("url_contains", "Bariloche"), ("title_contains", "Ada"))
    assert _check("any_of", arg) == (True, "")


def test_any_of_fails_with_every_reason():
    arg = (("url_contains", "Bariloche"), ("title_contains", "Spinetta"))
    ok, why = _check("any_of", arg)
    assert ok is False and why.startswith("none of") and "Bariloche" in why and "Spinetta" in why


# --- loading and validation -----------------------------------------------------------------


def _write(tmp_path, body: str) -> str:
    path = tmp_path / "tasks.yaml"
    path.write_text(body, encoding="utf-8")
    return str(path)


VALID = """
- id: one
  say: {es: "hola", en: "hi"}
  start: ['open_url "https://example.com"']
  expect:
    - url_contains: "example.com"
  max_seconds: 30
  tags: [web]
"""


def test_load_reads_a_valid_task(tmp_path):
    (task,) = T.load(_write(tmp_path, VALID))
    assert task.id == "one"
    assert task.say == {"es": "hola", "en": "hi"}
    assert task.start == ('open_url "https://example.com"',)
    assert task.expect == (("url_contains", "example.com"),)
    assert task.tags == ("web",)


def test_load_refuses_an_unknown_check_and_names_the_task(tmp_path):
    body = VALID + """
- id: two
  say: {es: "dos", en: "two"}
  expect:
    - url_looks_like: "x"
  max_seconds: 20
  tags: [web]
"""
    with pytest.raises(ValueError, match="two.*unknown check"):
        T.load(_write(tmp_path, body))


def test_load_refuses_a_task_missing_a_language(tmp_path):
    body = """
- id: half
  say: {es: "hola"}
  expect:
    - url_contains: "x"
  max_seconds: 20
  tags: [web]
"""
    with pytest.raises(ValueError, match="half.*missing the request in en"):
        T.load(_write(tmp_path, body))


def test_load_refuses_a_bad_check_shape_and_a_bad_regex(tmp_path):
    with pytest.raises(ValueError, match="single"):
        T.load(_write(tmp_path, VALID.replace('- url_contains: "example.com"',
                                              '- {url_contains: "example.com", url_matches: "x"}')))
    with pytest.raises(ValueError, match="bad regex"):
        T.load(_write(tmp_path, VALID.replace('url_contains: "example.com"', 'url_matches: "("')))


def test_load_refuses_an_action_matches_with_a_bad_regex(tmp_path):
    with pytest.raises(ValueError, match="action_matches has a bad regex"):
        T.load(_write(tmp_path, VALID.replace('url_contains: "example.com"', 'action_matches: "("')))


def test_load_refuses_a_seen_text_that_is_not_a_mapping(tmp_path):
    body = VALID.replace('- url_contains: "example.com"', '- seen_text: "hola"')

    with pytest.raises(ValueError, match="seen_text takes has, lacks, below or right_of"):
        T.load(_write(tmp_path, body))


def test_load_refuses_a_seen_relation_that_is_not_a_pair(tmp_path):
    body = VALID.replace('- url_contains: "example.com"', '- seen_text: {below: ["uno"]}')

    with pytest.raises(ValueError, match="below takes two texts"):
        T.load(_write(tmp_path, body))


def test_load_refuses_a_seen_text_with_an_unknown_key(tmp_path):
    body = VALID.replace('- url_contains: "example.com"', '- seen_text: {above: ["uno", "dos"]}')

    with pytest.raises(ValueError, match="seen_text does not know"):
        T.load(_write(tmp_path, body))


def test_list_prints_the_tasks_of_a_file_and_runs_none(tmp_path, capsys):
    path = _write(tmp_path, VALID)

    code = T.main(["--file", path, "--list"])

    assert code == 0
    assert capsys.readouterr().out.splitlines() == ["one  [web]  hola", "1 tasks"]


def test_list_refuses_a_file_that_does_not_validate(tmp_path):
    path = _write(tmp_path, VALID.replace("max_seconds: 30", "max_seconds: 0"))

    with pytest.raises(ValueError, match="max_seconds"):
        T.main(["--file", path, "--list"])


def test_load_refuses_a_bad_max_seconds(tmp_path):
    with pytest.raises(ValueError, match="max_seconds"):
        T.load(_write(tmp_path, VALID.replace("max_seconds: 30", "max_seconds: 0")))


def test_load_refuses_any_of_with_an_unknown_check(tmp_path):
    body = VALID.replace('- url_contains: "example.com"',
                         '- any_of:\n        - url_contains: "example.com"\n        - nope: "x"')
    with pytest.raises(ValueError, match="unknown check"):
        T.load(_write(tmp_path, body))


def test_the_shipped_task_file_is_valid_and_covers_both_languages():
    tasks = T.load(os.path.join(L.ROOT, "data", "eval", "agent_tasks.yaml"))
    assert len(tasks) >= 30                       # the file grows as flows are added
    assert len({t.id for t in tasks}) == len(tasks)   # every id once
    for task in tasks:
        assert set(task.say) == {"es", "en"}
        assert task.say["es"] and task.say["en"]
        assert task.expect and task.max_seconds > 0 and task.tags


# --- the runner -----------------------------------------------------------------------------


class FakeHost:
    def __init__(self, state: dict | None = None, seen_texts: list | None = None):
        self.state_ = dict(state or STATE)
        self.seen_texts = list(seen_texts or [])
        self.lines: list[str] = []
        self.tidied = 0
        self.stopped = 0

    def run_line(self, line: str) -> None:
        self.lines.append(line)

    def state(self) -> dict:
        return {**self.state_, "seen_text": list(self.seen_texts)}

    def tidy(self) -> None:
        self.tidied += 1

    def stop(self) -> None:
        self.stopped += 1


def _task(id="t", say=None, start=(), expect=(), max_seconds=5.0, tags=("web",)) -> T.Task:
    return T.Task(id=id, say=say or {"es": "hola", "en": "hi"}, start=tuple(start),
                  expect=tuple(expect), max_seconds=max_seconds, tags=tuple(tags))


def _agent(**result):
    def call(request, lang):
        call.seen = (request, lang)
        return result
    return call


def test_a_passing_task_runs_the_start_lines_asks_the_agent_and_tidies():
    host = FakeHost({**STATE, "sandbox": "/tmp/sbox", "url": "https://example.com", "front_app": "com.apple.finder"})
    task = _task(say={"es": "hola", "en": "hi"}, start=['open_path "{sandbox}"'],
                 expect=(("url_contains", "example.com"),))
    agent = _agent(answer="hi", steps=3, cloud_calls=1, cost_usd=0.002, error="")

    result = T.run_task(task, "es", agent, host)

    assert result.ok is True and result.reason == ""
    assert result.steps == 3 and result.cloud_calls == 1 and result.cost_usd == pytest.approx(0.002)
    assert host.lines == ['open_path "/tmp/sbox"']           # {sandbox} expanded before running
    assert agent.seen == ("hola", "es")
    assert host.tidied == 1


def test_the_lines_the_agent_carried_out_reach_the_checks():
    host = FakeHost()
    task = _task(expect=(("action_matches", r"^drag #\d+ 10 20 300 400$"),))
    agent = _agent(actions=["drag #1 10 20 300 400"], done_lines=["drag #1 10 20 300 400"], error="")

    result = T.run_task(task, "es", agent, host)

    assert result.ok is True and result.reason == ""


def test_the_text_the_host_read_from_the_window_reaches_the_check():
    host = FakeHost(seen_texts=[("Hola", [100.0, 100.0, 80.0, 30.0])])
    task = _task(expect=(("seen_text", {"has": ["hola"]}),))

    result = T.run_task(task, "es", _agent(error=""), host)

    assert result.ok is True and result.reason == ""


def test_a_line_the_agent_tried_but_did_not_carry_out_does_not_count():
    host = FakeHost()
    task = _task(expect=(("action_matches", r"^drag "),))
    agent = _agent(actions=["drag #1 10 20 300 400"], done_lines=[], error="")

    result = T.run_task(task, "es", agent, host)

    assert result.ok is False and "carried out" in result.reason


def test_a_failed_check_is_a_failed_task_with_its_reason():
    host = FakeHost({**STATE, "url": "https://other.example"})
    result = T.run_task(_task(expect=(("url_contains", "example.com"),)), "es", _agent(error=""), host)

    assert result.ok is False
    assert "does not contain" in result.reason
    assert host.tidied == 1


def test_an_agent_that_raises_is_a_failed_task_with_its_message():
    def boom(request, lang):
        raise ValueError("planner exploded")

    host = FakeHost()
    result = T.run_task(_task(expect=(("url_contains", "x"),)), "es", boom, host)

    assert result.ok is False
    assert "planner exploded" in result.reason
    assert host.tidied == 1


def test_an_agent_error_string_is_a_failed_task():
    host = FakeHost()
    result = T.run_task(_task(expect=(("url_contains", STATE["url"]),)), "es",
                        _agent(error="could not plan"), host)
    assert result.ok is False and result.reason == "could not plan"
    assert host.tidied == 1


def test_a_slow_agent_times_out_stops_the_host_and_still_tidies():
    host = FakeHost()

    def slow(request, lang):
        time.sleep(0.5)
        return {"error": ""}

    result = T.run_task(_task(max_seconds=0.05, expect=(("url_contains", STATE["url"]),)), "es", slow, host)

    assert result.ok is False and result.reason == "timeout"
    assert host.stopped == 1
    assert host.tidied == 1


def test_a_task_that_raises_before_the_agent_is_still_tidied():
    class BrokenHost(FakeHost):
        def run_line(self, line):
            raise OSError("no Accessibility")

    host = BrokenHost()
    result = T.run_task(_task(start=("open_url \"https://x\"",), expect=(("url_contains", "x"),)),
                        "es", _agent(error=""), host)

    assert result.ok is False and "no Accessibility" in result.reason
    assert host.tidied == 1


# --- the report -----------------------------------------------------------------------------


def _result(id: str, ok: bool, seconds: float, cost: float = 0.0, tags=("web",), reason: str = "") -> T.TaskResult:
    return T.TaskResult(id=id, lang="es", ok=ok, seconds=seconds, steps=1, cloud_calls=0,
                        cost_usd=cost, reason=reason, tags=tuple(tags))


def test_report_has_a_row_per_task_and_the_totals():
    results = [
        _result("a", True, 1.0, cost=0.001, tags=("web", "search")),
        _result("b", True, 3.0, cost=0.002, tags=("web",)),
        _result("c", False, 2.0, reason="url does not contain x", tags=("files",)),
    ]
    text = T.report(results)

    assert "| a | ok | 1.0 |" in text
    assert "| c | BAD | 2.0 |" in text and "url does not contain x" in text
    assert "success 67% (2/3)" in text
    assert "median 2.0" in text and "p90 2.8" in text
    assert "$0.0030" in text


def test_report_splits_the_numbers_by_tag():
    results = [
        _result("a", True, 2.0, tags=("web",)),
        _result("b", False, 4.0, tags=("web", "files")),
    ]
    text = T.report(results)

    assert "| web | 2 | 50% | 2.0 |" in text
    assert "| files | 1 | 0% | None |" in text
