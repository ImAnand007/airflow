from __future__ import annotations

import queue
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import numpy as np

from ..actions import Action
from ..audio import MicrophoneUnavailable
from ..audio import SR as MICROPHONE_RATE
from ..host.schema import Host
from ..judge.schema import Judge
from ..result import STALE, STOPPED, Result
from ..revision import STALE_READ
from ..snapshot import Snapshot
from ..stopflag import StopFlag
from . import lines, tools
from .agent import LiveAgent, LiveDeps
from .batches import ensure_target, run_mark
from .judge import ScreenJudge
from .messages import task_message
from .perception import LiveObservation
from .pictures import screen_pictures
from .resolver import Resolver
from .runner import ConversationRunner, SessionTap
from .schema import RealtimeBackend, RealtimeError
from .task import DelegatedTask, TaskOutcome, TaskState, run_as_task

if TYPE_CHECKING:
    from ..executor import Executor
    from ..guide.gate import Guide
    from ..session import Session

GEMINI = "gemini"
OPENAI = "openai"
BACKENDS = (GEMINI, OPENAI)
GEMINI_KEY = "GEMINI_API_KEY"
OPENAI_KEY = "OPENAI_API_KEY"
MICROPHONE_PERMISSION = "microphone"
NO_KEY_MESSAGE = "the live conversation needs an API key in the keychain: it was not started"
NO_MICROPHONE_MESSAGE = "the microphone is not allowed: the live conversation was not started"
NO_DEVICE_MESSAGE = "the microphone could not be opened: the live conversation was not started"
NOT_OPENED_MESSAGE = "the live conversation could not be opened: it was not started"


@runtime_checkable
class LiveCommand(Protocol):
    """The live command the conversation borrows the executor and the session from."""

    ex: Executor
    session: Session
    cloud: Session | None
    guide: Guide
    refresh_planner: Callable[[], None] | None


@runtime_checkable
class ServiceParts(Protocol):
    """The running service as the conversation sees it: its screen, its session and its listener."""

    reader: object
    live: LiveCommand
    default_lang: str
    stop_flag: StopFlag
    warnings: list[str]
    audio_out: object | None
    task: DelegatedTask | None

    def _emit(self, kind: str, data: dict) -> None:
        """Report one event to the user."""


def conversation(service_parts: ServiceParts) -> ConversationRunner | None:
    """Build the saved live conversation, or use the command loop when unavailable."""
    setting = saved_conversation_backend()
    if not setting:
        return None

    from .. import host

    return build(setting, host.current(), service_parts)


def saved_conversation_backend(reader: Callable[[], str] | None = None) -> str:
    """Read the selected backend, returning an empty string when disabled."""
    if reader is None:
        from .. import preferences

        reader = getattr(preferences, "conversation", None)

    chosen = str(reader()) if callable(reader) else ""

    return chosen if chosen in BACKENDS else ""


def build(setting: str, host: Host, parts: ServiceParts) -> ConversationRunner | None:
    """Build a runner or return a warning when the session cannot open."""
    if setting not in BACKENDS:
        return None

    key = host.secrets.get(GEMINI_KEY if setting == GEMINI else OPENAI_KEY)
    if not key:
        parts.warnings.append(NO_KEY_MESSAGE)
        return None

    if host.permissions.status().get(MICROPHONE_PERMISSION) is False:
        parts.warnings.append(NO_MICROPHONE_MESSAGE)
        return None

    backend = _backend(setting, key)
    try:
        backend.open(tools.setup(parts.default_lang))
    except RealtimeError:
        parts.warnings.append(NOT_OPENED_MESSAGE)
        return None

    return _runner(backend, host, parts)


def _backend(setting: str, key: str) -> RealtimeBackend:
    if setting == GEMINI:
        from ..host.gemini_socket import open_socket
        from .gemini import GeminiLive

        return GeminiLive(open_socket=open_socket, api_key=key)

    from ..host.websocket import open_socket as open_websocket
    from .openai import OpenAIRealtime

    return OpenAIRealtime(open_socket=open_websocket, api_key=key, model="")


def _runner(backend: RealtimeBackend, host: Host, parts: ServiceParts) -> ConversationRunner | None:
    """The runner of an open session, or None when the microphone will not open."""
    try:
        microphone = OpenMicrophone(host.audio.mic())
    except MicrophoneUnavailable:
        parts.warnings.append(NO_DEVICE_MESSAGE)
        backend.close()
        return None

    fresh_read = _screen_reader(parts, fresh=True)
    read_screen = _screen_reader(parts)
    pictures = screen_pictures(host, parts.reader, read_screen)
    observation = LiveObservation(pictures.screen, parts.stop_flag.is_set, parts.live.session.watches)
    judge = ScreenJudge(fresh_read, parts.reader, lambda: _judge(parts))
    tap = SessionTap(backend, parts._emit, parts.default_lang, picture_permission=pictures.is_still_authorized)
    pictures = replace(pictures, on_capture=observation.on_capture, on_authorize=tap.authorize_picture)
    task = _task_runner(parts)
    parts.task = task
    agent: LiveAgent | None = None
    deps = LiveDeps(
        read_screen=judge.read_screen,
        take_picture=pictures,
        observation=observation,
        run=_run(parts, fresh_read, observation,
                 lambda: agent is not None and agent.is_stopped()),
        judge=judge,
        show=_show(parts),
        mark=_mark(parts, read_screen),
        task=task,
        is_guided=lambda: _adopt_saved_mode(parts),
        audio_out=host.voice.audio_out(),
        stop_flag=parts.stop_flag,
    )
    parts.audio_out = deps.audio_out      # the stop key silences this player the moment it is pressed
    agent = LiveAgent(tap, deps, language=parts.default_lang)

    return ConversationRunner(tap, agent, microphone, time.monotonic, parts.stop_flag, task)


class OpenMicrophone:
    """The microphone the conversation listens through, opened for the life of the loop."""

    sample_rate = MICROPHONE_RATE

    def __init__(self, source: object) -> None:
        self._source = source

    def __enter__(self) -> OpenMicrophone:
        """Open the stream. Raises MicrophoneUnavailable when the device will not open."""
        self._source.__enter__()

        return self

    def __exit__(self, exception_type: object, exception: object, traceback: object) -> None:
        """Close the stream, whatever ended the loop."""
        self._source.__exit__(exception_type, exception, traceback)

    def read(self, timeout_in_seconds: float) -> np.ndarray | None:
        """The next chunk of audio, or None when none arrived in time."""
        try:
            return self._source.q.get(timeout=timeout_in_seconds)
        except queue.Empty:
            return None


def _screen_reader(parts: ServiceParts, *, fresh: bool = False) -> Callable[[], Snapshot]:
    from .. import axtree, reuse

    reads = parts.live.session.watches
    if reads is None:
        return lambda: axtree.capture(parts.reader, menus=True)
    if fresh:
        return lambda: reuse.capture_fresh(parts.reader, reads, menus=True)

    return lambda: reuse.capture(parts.reader, reads, menus=True)


def _run(parts: ServiceParts, read_screen: Callable[[], Snapshot],
         observation: LiveObservation | None = None,
         is_cancelled: Callable[[], bool] | None = None) -> Callable[[Action], Result]:
    executor = _executor(parts)

    def run(action: Action) -> Result:
        _adopt_saved_mode(parts)
        parts._emit("state", {"value": "working"})
        try:
            fresh = read_screen()
            current = observation is None or observation.is_current(action, fresh)
            if parts.stop_flag.is_set() or (is_cancelled is not None and is_cancelled()):
                return Result(STOPPED, action.line())
            if not current:
                return Result(STALE, action.line(), STALE_READ)

            _adopt_saved_mode(parts)
            ensure_target(parts.reader)
            return executor.run(action, fresh, parts.default_lang)
        finally:
            parts._emit("state", {"value": "listening"})

    return run


def _mark(parts: ServiceParts, read_screen: Callable[[], Snapshot]) -> Callable[[Sequence[str]], Result | None]:
    executor = _executor(parts)
    resolver = Resolver()

    def mark(raw_lines: Sequence[str]) -> Result | None:
        snapshot = read_screen()
        if parts.stop_flag.is_set():
            return Result(STOPPED, "mark")
        _adopt_saved_mode(parts)
        return run_mark(raw_lines, lambda raw: _parse(raw, resolver, snapshot),
                        lambda action: executor.run(action, snapshot, parts.default_lang))

    return mark


def _parse(raw: str, resolver: Resolver, snapshot: Snapshot) -> Action | None:
    return lines.parse(raw, lambda description: resolver.find(description, snapshot), lambda token: None)


def _executor(parts: ServiceParts) -> Executor:
    return parts.live.ex


def _judge(parts: ServiceParts) -> Judge:
    from ..judge import factory, settings

    refresher = getattr(parts.live, "refresh_planner", None)
    if callable(refresher):
        refresher()
    cloud = parts.live.cloud
    return factory.build(settings.current(), cloud.brain if cloud is not None else None)


def _show(parts: ServiceParts) -> Callable[[str], None]:
    def show(text: str) -> None:
        parts._emit("answer", {"text": text, "lang": parts.default_lang})

    return show


def _task_runner(parts: ServiceParts) -> DelegatedTask:
    def run(text: str) -> TaskOutcome:
        if _adopt_saved_mode(parts):
            return TaskOutcome(TaskState.STOPPED)
        refresher = getattr(parts.live, "refresh_planner", None)
        if callable(refresher):
            refresher()
        cloud = parts.live.cloud
        if cloud is None:
            return TaskOutcome(TaskState.FAILED, task_message(parts.default_lang, "needs_planner"))
        if task.should_stop():
            return TaskOutcome(TaskState.STOPPED)
        return run_as_task(cloud, text, parts.default_lang)

    task = DelegatedTask(run, parts.live.ex.stop, parts.default_lang)
    return task


def _adopt_saved_mode(parts: ServiceParts) -> bool:
    parts.live.guide.set("", parts.default_lang)
    return parts.live.guide.is_active()
