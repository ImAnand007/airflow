from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from runtime.errors import Interrupted
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, Dispatch, VisualDispatch
from runtime.intelligence.interruptible import CHECKED_EVERY_IN_SECONDS, LONGEST_ENDING_IN_SECONDS
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Event
from runtime.planner import ChatBrain, request_timeout
from runtime.providers.anthropic import AnthropicBrain
from runtime.providers.base import Brain
from runtime.providers.process import Subprocess
from runtime.providers.program import ProgramBrain
from runtime.revision import Revision
from runtime.safety import StopFlag
from tests.moving.worlds import LiveSession, quiet
from tests.support.waiting import wait_until

LIMITED = Policy(limit_cents=500)
SILENCE_IN_SECONDS = 20.0       # how long the model says nothing: a request that waits for it ends far too late
LATEST_END_IN_SECONDS = 2.0     # after the stop, on a machine that is busy with something else
LINE = b'data: {"choices":[{"delta":{"content":"wait\\n"}}]}\n\n'
ENDING = (b'data: {"choices":[{"delta":{},"finish_reason":"stop"}],'
          b'"usage":{"prompt_tokens":100,"completion_tokens":20}}\n\ndata: [DONE]\n\n')


class SilentReply(httpx.SyncByteStream):
    def __init__(self, before: bytes, silence: threading.Event) -> None:
        self.before, self.silence = before, silence
        self.is_closed = False

    def __iter__(self) -> Iterator[bytes]:
        yield self.before
        self.silence.wait(SILENCE_IN_SECONDS)
        yield LINE
        yield ENDING

    def close(self) -> None:
        self.is_closed = True


class Service:
    """An API that takes a request, says so much and then nothing, and answers the ones after it at once."""

    def __init__(self, before: bytes = b": waiting\n\n") -> None:
        self.silence, self.asked = threading.Event(), threading.Event()
        self.silent = SilentReply(before, self.silence)
        self.requests: list[dict[str, object]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200)
        self.requests.append(json.loads(request.content))
        self.asked.set()
        is_first = len(self.requests) == 1

        return httpx.Response(200, stream=self.silent) if is_first else httpx.Response(200, content=LINE + ENDING)

    def chat(self) -> ChatBrain:
        brain = ChatBrain("gemini", api_key="fake")
        brain.http.close()
        brain.http = httpx.Client(transport=httpx.MockTransport(self), timeout=request_timeout("gemini", 30.0))

        return brain


class Account:
    def __init__(self, folder: Path) -> None:
        self.path, self.stop = folder / "usage.sqlite3", StopFlag()
        self.revision = Revision(self.stop)
        self.events: list[Event] = []
        self.measurement = Measurement(self)

    def record(self, event: Event) -> bool:
        self.events.append(event)
        return True

    def dispatch(self, brain: Brain, policy: Policy = LIMITED, kind: type[Dispatch] = VisualDispatch) -> Dispatch:
        return kind(brain, Controls(policy, Allowance(self.path), self.measurement, lambda: not self.stop.is_set(),
                                    revision=self.revision))

    def month(self) -> tuple[float, int, int]:
        with sqlite3.connect(self.path) as database:
            return database.execute("SELECT usd, pending, incomplete FROM allowance").fetchone()


@pytest.fixture
def account(tmp_path: Path) -> Iterator[Account]:
    account = Account(tmp_path)
    yield account

    account.measurement.close()


@pytest.fixture
def service() -> Iterator[Service]:
    service = Service()
    yield service

    service.silence.set()


def seconds_to_end(account: Account, asked: threading.Event, run: Callable[[], object]) -> float:
    """How long after the stop a request ends, when it is stopped once its model was asked."""
    stopped_at: list[float] = []

    def stop() -> None:
        asked.wait(SILENCE_IN_SECONDS)
        time.sleep(CHECKED_EVERY_IN_SECONDS)
        stopped_at.append(time.monotonic())
        account.stop.set()

    threading.Thread(target=stop, daemon=True).start()
    run()

    return time.monotonic() - stopped_at[0]


def lines_of(dispatch: Dispatch) -> list[str]:
    return [action.line() for action in dispatch.plan("en", "wait for it", None, [])]


def stopped(dispatch: Dispatch) -> None:
    with pytest.raises(Interrupted):
        lines_of(dispatch)


def test_a_wait_for_a_silent_model_ends_under_a_fifth_of_a_second_after_the_stop() -> None:
    assert CHECKED_EVERY_IN_SECONDS + LONGEST_ENDING_IN_SECONDS < 0.2


def test_a_stop_ends_the_request_while_a_chat_model_is_silent(account: Account, service: Service) -> None:
    dispatch = account.dispatch(service.chat())

    assert seconds_to_end(account, service.asked, lambda: stopped(dispatch)) < LATEST_END_IN_SECONDS


def test_a_stop_ends_the_request_while_the_native_anthropic_model_is_silent(account: Account, service: Service) -> None:
    http = httpx.Client(transport=httpx.MockTransport(service), timeout=request_timeout("anthropic", 30.0))
    dispatch = account.dispatch(AnthropicBrain(api_key="fake", http=http), Policy(primary="anthropic"))

    assert seconds_to_end(account, service.asked, lambda: stopped(dispatch)) < LATEST_END_IN_SECONDS


def test_a_stop_ends_the_request_and_the_program_while_a_subscription_thinks(account: Account, tmp_path: Path) -> None:
    started: list[Subprocess] = []
    asked = threading.Event()

    class Silent:
        finished = False

        def feed(self, line: str) -> str:
            return ""

    def runner(arguments: list[str], folder: str, timeout_in_seconds: float) -> Subprocess:
        started.append(Subprocess(arguments, folder, {"PATH": "/bin:/usr/bin"}, timeout_in_seconds))
        asked.set()
        return started[-1]

    brain = ProgramBrain("claude", "any", lambda system, request: ["/bin/sleep", str(SILENCE_IN_SECONDS)],
                         lambda call: Silent(), runner, str(tmp_path), SILENCE_IN_SECONDS, True)
    dispatch = account.dispatch(brain, Policy(), Dispatch)

    assert seconds_to_end(account, asked, lambda: stopped(dispatch)) < LATEST_END_IN_SECONDS
    assert wait_until(lambda: started[0]._process.poll() is not None)


def test_a_whole_task_ends_as_stopped_while_its_model_is_silent(account: Account, service: Service) -> None:
    session = LiveSession("done", draw=quiet)
    session.brain = account.dispatch(service.chat())
    session.ex.stop, session.revision = account.stop, account.revision
    reports: list[object] = []

    ended_after = seconds_to_end(account, service.asked, lambda: reports.append(session.handle("open the menu", "en")))

    assert ended_after < LATEST_END_IN_SECONDS
    assert reports[0].stopped and not reports[0].error


def test_a_stopped_silent_reply_is_settled_and_measured_once_and_the_next_request_runs(
    account: Account, service: Service,
) -> None:
    dispatch = account.dispatch(service.chat())
    seconds_to_end(account, service.asked, lambda: stopped(dispatch))
    left, month = dispatch.last, account.month()

    account.stop.clear()
    assert lines_of(dispatch) == ["wait"]
    settled_twice = account.month()
    service.silence.set()
    assert wait_until(lambda: service.silent.is_closed)
    account.measurement.close()

    assert month[0] > 0.001 and month[1:] == (0, 0)
    assert settled_twice[1:] == (0, 0)
    assert account.month() == settled_twice
    assert [event.outcome for event in account.events] == ["interrupted", "ok"]
    assert left.text == "" and len(left.unsettled) == 1


def test_an_abandoned_reply_never_asks_the_model_again(account: Account) -> None:
    cut = b'data: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n'

    class CutLater(SilentReply):
        def __iter__(self) -> Iterator[bytes]:
            yield self.before
            self.silence.wait(SILENCE_IN_SECONDS)
            yield cut

    service = Service()
    service.silent = CutLater(b": waiting\n\n", service.silence)
    dispatch = account.dispatch(service.chat())
    seconds_to_end(account, service.asked, lambda: stopped(dispatch))

    account.stop.clear()
    service.silence.set()
    assert wait_until(lambda: service.silent.is_closed)
    time.sleep(CHECKED_EVERY_IN_SECONDS)

    assert len(service.requests) == 1


def test_a_request_left_before_it_was_sent_costs_nothing(account: Account, service: Service) -> None:
    preparing, go_on = threading.Event(), threading.Event()

    class SlowToPrepare(ChatBrain):
        def _stream(self, *arguments: object) -> Iterator[object]:
            preparing.set()
            go_on.wait(SILENCE_IN_SECONDS)
            yield from super()._stream(*arguments)

    brain = SlowToPrepare("gemini", api_key="fake")
    brain.http.close()
    brain.http = service.chat().http
    dispatch = account.dispatch(brain)

    seconds_to_end(account, preparing, lambda: stopped(dispatch))
    account.stop.clear()
    go_on.set()
    time.sleep(CHECKED_EVERY_IN_SECONDS)

    assert account.month() == (0.0, 0, 0)
    assert service.requests == []
