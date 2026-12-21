"""The stage the start lines set: a line that did not happen, or an app or page that is not in
front when the stage ends, fails the setup of the task instead of being measured as the agent's.
No Mac, no model: the host is a fake and every step is observed.
"""
from __future__ import annotations

from benchmark import tasks as T


class Result:
    def __init__(self, ok: bool, detail: str = "") -> None:
        self.ok, self.detail = ok, detail


class FakeHost:
    def __init__(self, state: dict, results: dict | None = None) -> None:
        self.state_ = dict(state)
        self.results = results or {}
        self.lines: list[str] = []
        self.tidied = 0

    def run_line(self, line: str) -> Result | None:
        self.lines.append(line)
        return self.results.get(line)

    def state(self) -> dict:
        return {**self.state_, "seen_text": []}

    def tidy(self) -> None:
        self.tidied += 1


def _task(start: tuple[str, ...]) -> T.Task:
    return T.Task(id="t", say={"es": "hola", "en": "hi"}, start=start,
                  expect=(("url_contains", "example.com"),), max_seconds=5.0, tags=("web",))


def _agent(request: str, lang: str) -> dict:
    return {"steps": 1, "error": ""}


def test_a_start_line_that_was_not_done_is_a_setup_failure():
    line = 'open_url "https://example.com"'
    host = FakeHost({"url": "https://example.com"}, {line: Result(False, "the browser refused")})

    result = T.run_task(_task((line,)), "es", _agent, host)

    assert result.setup_failed == 1 and result.ok is False
    assert line in result.reason and "the browser refused" in result.reason


def test_a_start_line_that_was_done_does_not_fail_the_setup():
    line = 'open_url "https://example.com"'
    host = FakeHost({"url": "https://example.com"}, {line: Result(True)})

    result = T.run_task(_task((line,)), "es", _agent, host)

    assert result.setup_failed == 0 and result.ok is True


def test_a_page_the_stage_did_not_open_is_a_setup_failure(monkeypatch):
    monkeypatch.setattr(T, "SETUP_FRONT_WAIT_IN_SECONDS", 0.0)
    host = FakeHost({"url": "https://previous.example"})

    result = T.run_task(_task(('open_url "https://example.com"',)), "es", _agent, host)

    assert result.setup_failed == 1 and "not in front" in result.reason


def test_the_stage_page_is_compared_by_host_and_path():
    host = FakeHost({"url": "https://example.com/landing?q=1"})

    result = T.run_task(_task(('open_url "https://example.com/landing"',)), "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0


def test_an_app_the_stage_opened_is_read_back_by_bundle_id():
    host = FakeHost({"front_app": "com.apple.textedit", "url": "https://example.com"})

    result = T.run_task(_task(('open_app "TextEdit"', "key cmd+n")), "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0 and host.lines == ['open_app "TextEdit"', "key cmd+n"]


def test_a_folder_the_stage_opened_is_read_back_by_finders_bundle_id():
    host = FakeHost({"front_app": "com.apple.finder", "url": "https://example.com"})

    result = T.run_task(_task(('open_path "{sandbox}"',)), "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0
