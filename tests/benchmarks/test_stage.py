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


def test_the_stage_page_is_compared_by_host():
    host = FakeHost({"url": "https://example.com/landing?q=1"})

    result = T.run_task(_task(('open_url "https://example.com/landing"',)), "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0


def test_the_stage_accepts_a_redirect_on_the_same_host():
    host = FakeHost({"url": "https://es.wikipedia.org/wiki/San_Carlos_de_Bariloche"})
    task = T.Task(id="t", say={"es": "hola", "en": "hi"}, start=('open_url "https://es.wikipedia.org/wiki/Bariloche"',),
                  expect=(("url_contains", "Bariloche"),), max_seconds=5.0, tags=("web",))

    result = T.run_task(task, "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0


def test_the_stage_accepts_a_dropped_www_on_the_same_site():
    host = FakeHost({"url": "https://chess.com/play/computer"})
    task = T.Task(id="t", say={"es": "hola", "en": "hi"}, start=('open_url "https://www.chess.com/play/computer"',),
                  expect=(("url_contains", "chess.com"),), max_seconds=5.0, tags=("web",))

    result = T.run_task(task, "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0


def test_an_app_the_stage_opened_is_read_back_by_bundle_id():
    host = FakeHost({"front_app": "com.apple.textedit", "url": "https://example.com"})

    result = T.run_task(_task(('open_app "TextEdit"', "key cmd+n")), "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0 and host.lines == ['open_app "TextEdit"', "key cmd+n"]


def test_a_folder_the_stage_opened_is_read_back_by_finders_bundle_id():
    host = FakeHost({"front_app": "com.apple.finder", "url": "https://example.com"})

    result = T.run_task(_task(('open_path "{sandbox}"',)), "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0


def test_a_different_page_on_the_same_host_is_a_setup_failure(monkeypatch):
    monkeypatch.setattr(T, "SETUP_FRONT_WAIT_IN_SECONDS", 0.0)
    task = T.Task(id="t", say={"es": "hola", "en": "hi"},
                  start=('open_url "https://en.wikipedia.org/wiki/Ada_Lovelace"',),
                  expect=(("url_contains", "Ada_Lovelace"),), max_seconds=5.0, tags=("web",))
    host = FakeHost({"url": "https://en.wikipedia.org/wiki/Charles_Babbage"})

    result = T.run_task(task, "es", _agent, host)

    assert result.setup_failed == 1 and result.ok is False
    assert result.reason.startswith("SETUP")


def test_the_stage_navigates_again_once_before_it_fails(monkeypatch):
    monkeypatch.setattr(T, "SETUP_FRONT_WAIT_IN_SECONDS", 0.0)
    line = 'open_url "https://en.wikipedia.org/wiki/Ada_Lovelace"'
    host = FakeHost({"url": "https://en.wikipedia.org/wiki/Charles_Babbage"})

    T.run_task(_task((line,)), "es", _agent, host)

    assert host.lines == [line, line]


def test_the_stage_accepts_a_scheme_and_trailing_slash_change():
    task = T.Task(id="t", say={"es": "hola", "en": "hi"},
                  start=('open_url "https://example.com/article/"',),
                  expect=(("url_contains", "example.com"),), max_seconds=5.0, tags=("web",))
    host = FakeHost({"url": "http://example.com/article"})

    result = T.run_task(task, "es", _agent, host)

    assert result.ok is True and result.setup_failed == 0
