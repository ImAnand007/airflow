from __future__ import annotations

import time
from collections.abc import Callable, Iterator

import pytest

from runtime.actions import Action
from runtime.axtree import Snapshot
from runtime.executor import DONE, FAILED, Result
from runtime.fast import BRAIN, READY, Step
from runtime.live import LiveCommand
from runtime.safety import StopFlag
from runtime.session import Report

IDENTIFYING_URL = "https://private.example/patient/42"
TYPED_TEXT = "synthetic typed passport 1234"
PAGE_LABEL = "Synthetic page label for Ana"


class FakeReader:
    def front(self) -> dict[str, str]:
        return {"name": "Notes", "path": "/Applications/Notes.app", "bundle_id": "com.apple.Notes"}

    def pump(self, seconds: float) -> None:
        pass


class FakeExecutor:
    def __init__(self, statuses: dict[str, str] | None = None, details: dict[str, str] | None = None) -> None:
        self.stop = StopFlag()
        self.dry_run = False
        self.browser: str | None = None
        self.last_opened: str | None = None
        self.statuses = statuses or {}
        self.details = details or {}
        self.ran: list[str] = []

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        line = action.line()
        self.ran.append(line)
        return Result(self.statuses.get(line, DONE), line, detail=self.details.get(line, ""))

    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        return True


class FakeSession:
    def __init__(self, error: str = "") -> None:
        self.reader = FakeReader()
        self.brain = object()
        self.error = error
        self.calls: list[str] = []

    def handle(self, transcript: str, lang: str, t0: float | None = None, **kwargs: object) -> Report:
        self.calls.append(transcript)
        report = Report(lang=lang, transcript=transcript)
        report.error = self.error
        return report


class FakeRouter:
    _memory = None

    def __init__(self, table: dict[str, list[tuple]]) -> None:
        self.table = table

    def parse(self, text: str, lang: str, final: bool = False, quiet_ms: float = 0.0,
              site: str | None = None) -> list[Step]:
        return [Step(*step) for step in self.table.get(text, [])]

    def language(self, text: str, code: str) -> str:
        return code

    def is_task(self, steps: list[Step], text: str, code: str) -> bool:
        return False

    def task_like(self, text: str, code: str) -> bool:
        return False


BuiltCommand = tuple[
    LiveCommand,
    FakeExecutor,
    FakeSession,
    list[str],
    list[tuple[str, dict[str, object]]],
]
BuildCommand = Callable[..., BuiltCommand]


@pytest.fixture(autouse=True)
def default_log(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREEFALL_LOG", raising=False)
    monkeypatch.delenv("CHE_LOG", raising=False)


@pytest.fixture
def commands() -> Iterator[BuildCommand]:
    created: list[LiveCommand] = []

    def build(table: dict[str, list[tuple]], *, statuses: dict[str, str] | None = None,
              details: dict[str, str] | None = None, session_error: str = "") -> BuiltCommand:
        logs: list[str] = []
        events: list[tuple[str, dict[str, object]]] = []
        session = FakeSession(session_error)
        executor = FakeExecutor(statuses, details)
        command = LiveCommand(
            session,
            executor,
            router=FakeRouter(table),
            log=lambda *parts: logs.append(" ".join(str(part) for part in parts)),
            on_event=lambda kind, data: events.append((kind, dict(data))),
            decide=lambda note: None,
        )
        created.append(command)
        return command, executor, session, logs, events

    yield build
    for command in created:
        command.close()


def error_messages(events: list[tuple[str, dict[str, object]]]) -> list[str]:
    return [str(data.get("message", "")) for kind, data in events if kind == "error"]


def test_result_log_replaces_an_identifying_url_with_its_verb(commands: BuildCommand) -> None:
    command, _, _, logs, _ = commands({})
    result = Result(DONE, f'open_url "{IDENTIFYING_URL}"')
    step = Step(0, "open", BRAIN, None, "open private")

    command._result_report(step, "en", time.perf_counter(), result, f"the result of {IDENTIFYING_URL}")

    output = "\n".join(logs)
    assert IDENTIFYING_URL not in output
    assert "open_url" in output


def test_result_log_does_not_include_typed_text(commands: BuildCommand) -> None:
    command, _, _, logs, _ = commands({})
    result = Result(DONE, f'type #4 "{TYPED_TEXT}"')
    step = Step(0, "other", BRAIN, None, "type private")

    command._result_report(step, "en", time.perf_counter(), result, "typed text")

    output = "\n".join(logs)
    assert TYPED_TEXT not in output
    assert "type" in output


def test_result_log_does_not_include_a_page_label(commands: BuildCommand) -> None:
    command, _, _, logs, _ = commands({})
    detail = f"result 1: {PAGE_LABEL}"
    result = Result(DONE, "press #7")
    step = Step(0, "open", BRAIN, None, "open the first one")

    report = command._result_report(step, "en", time.perf_counter(), result, detail, "result")

    output = "\n".join(logs)
    assert PAGE_LABEL not in output
    assert "[result]" in output
    assert report.actions[0]["detail"] == detail


def test_an_earlier_failed_step_does_not_leak_payloads_in_the_report(commands: BuildCommand) -> None:
    failed_line = f'open_url "{IDENTIFYING_URL}"'
    text = "open private then type hello"
    table = {text: [(0, "open", READY, failed_line, "open private"),
                    (1, "other", BRAIN, None, "type hello")]}
    detail = f"failed while reading {PAGE_LABEL} and typing {TYPED_TEXT}"
    command, executor, session, _, events = commands(
        table, statuses={failed_line: FAILED}, details={failed_line: detail}
    )

    report = command.finish(text, "en")

    combined = "\n".join([report.error, *error_messages(events)])
    for secret in (IDENTIFYING_URL, PAGE_LABEL, TYPED_TEXT):
        assert secret not in combined
    assert "did not happen" in report.error
    assert "open_url -> failed" in report.error
    assert session.calls == [] and executor.ran == [failed_line]


def test_the_window_step_failure_does_not_leak_payloads_in_the_report(commands: BuildCommand) -> None:
    failed_line = f'type #4 "{TYPED_TEXT}"'
    text = "type private then move the window"
    table = {text: [(0, "other", READY, failed_line, "type private"),
                    (1, "other", READY, "window left", "move the window")]}
    detail = f"the element {PAGE_LABEL} at {IDENTIFYING_URL} did not accept the text"
    command, executor, _, _, events = commands(
        table, statuses={failed_line: FAILED}, details={failed_line: detail}
    )

    report = command.finish(text, "en")

    combined = "\n".join([report.error, *error_messages(events)])
    for secret in (IDENTIFYING_URL, PAGE_LABEL, TYPED_TEXT):
        assert secret not in combined
    assert "the step before the window did not happen" in report.error
    assert "type -> failed" in report.error
    assert executor.ran == [failed_line]


def test_a_brain_error_has_its_payloads_redacted_in_the_report_and_event(commands: BuildCommand) -> None:
    text = "do the private task"
    table = {text: [(0, "other", BRAIN, None, text)]}
    raw_error = f'failed at {IDENTIFYING_URL} with "{TYPED_TEXT}" and "{PAGE_LABEL}"'
    command, _, _, _, events = commands(table, session_error=raw_error)

    report = command.finish(text, "en")

    combined = "\n".join([report.error, *error_messages(events)])
    for secret in (IDENTIFYING_URL, PAGE_LABEL, TYPED_TEXT):
        assert secret not in combined
    assert report.error != ""
    assert error_messages(events) == [report.error]
