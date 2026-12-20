from __future__ import annotations

import queue
import time
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import numpy as np

from ..actions import Action, ParseError
from ..audio import MicrophoneUnavailable
from ..audio import SR as MICROPHONE_RATE
from ..host.schema import Host
from ..judge.schema import Judge
from ..result import Result
from ..snapshot import Snapshot
from ..stopflag import StopFlag
from . import lines, tools
from .agent import LiveAgent, LiveDeps
from .lines import ReferenceError
from .pictures import screen_pictures
from .resolver import Resolver
from .runner import ConversationRunner, SessionTap
from .schema import RealtimeBackend, RealtimeError
from .task import DelegatedTask, TaskOutcome, TaskState, outcome_of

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


@runtime_checkable
class ServiceParts(Protocol):
    """The running service as the conversation sees it: its screen, its session and its listener."""

    reader: object
    live: LiveCommand
    default_lang: str
    stop_flag: StopFlag
    warnings: list[str]
    audio_out: object | None

    def _emit(self, kind: str, data: dict) -> None:
        """Report one event to the user."""


def conversation(service_parts: ServiceParts) -> ConversationRunner | None:
    """The live conversation the saved setting asks for, or None to run the command loop.

    Args:
        service_parts: The running service the conversation works through.

    Returns:
        A runner ready to start, or None when no backend was asked for, its key is nowhere, the
        microphone is not allowed, or the session could not be opened. Every refusal is kept as a
        warning on the service.
    """
    setting = saved_conversation_backend()
    if not setting:
        return None

    from .. import host

    return build(setting, host.current(), service_parts)


def saved_conversation_backend(reader: Callable[[], str] | None = None) -> str:
    """The live-conversation backend the saved setting asks for, or "" when it asks for none.

    Args:
        reader: Where the saved setting comes from, `runtime/preferences.py` by default. A runtime
            whose preferences do not carry the setting yet asks for no conversation.

    Returns:
        `gemini`, `openai`, or "" when no live conversation was asked for.
    """
    if reader is None:
        from .. import preferences

        reader = getattr(preferences, "conversation", None)

    chosen = str(reader()) if callable(reader) else ""

    return chosen if chosen in BACKENDS else ""


def build(setting: str, host: Host, parts: ServiceParts) -> ConversationRunner | None:
    """The live conversation for this setting, or None with a warning when it cannot run.

    Args:
        setting: The saved conversation backend: `gemini`, `openai`, or anything else for none.
        host: The host the session is opened, heard and played through.
        parts: The running service the conversation works through.

    Returns:
        A runner ready to start, or None when no backend was asked for, its key is nowhere, the
        microphone is not allowed, or the session could not be opened.
    """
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
    """The runner of a session that is already open, or None when the microphone will not open."""
    try:
        microphone = OpenMicrophone(host.audio.mic())
    except MicrophoneUnavailable:
        parts.warnings.append(NO_DEVICE_MESSAGE)
        backend.close()
        return None

    read_screen = _screen_reader(parts)
    tap = SessionTap(backend, parts._emit, parts.default_lang)
    deps = LiveDeps(
        read_screen=read_screen,
        take_picture=screen_pictures(host, parts.reader, read_screen),
        run=_run(parts, read_screen),
        judge=_judge(parts),
        show=_show(parts),
        mark=_mark(parts, read_screen),
        task=_task_runner(parts),
        is_guided=lambda: _adopt_saved_mode(parts),
        audio_out=host.voice.audio_out(),
        stop_flag=parts.stop_flag,
    )
    parts.audio_out = deps.audio_out      # the stop key silences this player the moment it is pressed

    return ConversationRunner(tap, LiveAgent(tap, deps), microphone, time.monotonic, parts.stop_flag)


class OpenMicrophone:
    """The microphone the conversation listens through, opened for as long as the loop runs.

    The source is the host's microphone (`runtime/audio.py`): its chunks arrive in `q` as 16 kHz
    mono float32, and a read waits no longer than it is given.
    """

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


def _screen_reader(parts: ServiceParts) -> Callable[[], Snapshot]:
    """The app in front, given again from its last read while nothing can have changed."""
    from .. import axtree, reuse

    reads = parts.live.session.watches
    if reads is None:
        return lambda: axtree.capture(parts.reader, menus=True)

    return lambda: reuse.capture(parts.reader, reads, menus=True)


def _run(parts: ServiceParts, read_screen: Callable[[], Snapshot]) -> Callable[[Action], Result]:
    """The executor's entry point, so the risk checks and the stop guards apply unchanged."""
    executor = _executor(parts)

    def run(action: Action) -> Result:
        _adopt_saved_mode(parts)
        parts._emit("state", {"value": "working"})
        try:
            return executor.run(action, read_screen(), parts.default_lang)
        finally:
            parts._emit("state", {"value": "listening"})

    return run


def _mark(parts: ServiceParts, read_screen: Callable[[], Snapshot]) -> Callable[[Sequence[str]], None]:
    """Draw the given lines on the overlay, without acting on the Mac."""
    executor = _executor(parts)
    resolver = Resolver()

    def mark(raw_lines: Sequence[str]) -> None:
        snapshot = read_screen()
        for raw in lines.within_limit(raw_lines):
            action = _parse(raw, resolver, snapshot)
            if action is not None:
                executor.run(action, snapshot, parts.default_lang)

    return mark


def _parse(raw: str, resolver: Resolver, snapshot: Snapshot) -> Action | None:
    try:
        return lines.parse(raw, lambda description: resolver.find(description, snapshot), lambda token: None)
    except (ReferenceError, ParseError):
        return None


def _executor(parts: ServiceParts) -> Executor:
    return parts.live.ex


def _judge(parts: ServiceParts) -> Judge:
    from ..judge import factory, settings

    return factory.build(settings.current(), parts.live.session.brain)


def _show(parts: ServiceParts) -> Callable[[str], None]:
    """What the agent has to tell the user: shown on the overlay as an answer."""
    def show(text: str) -> None:
        parts._emit("answer", {"text": text, "lang": parts.default_lang})

    return show


def _task_runner(parts: ServiceParts) -> DelegatedTask:
    """Long work handed to the cloud planner, on its own thread and one task at a time."""
    def run(text: str) -> TaskOutcome:
        cloud = parts.live.cloud
        if cloud is None:
            from ..ownplanner import NEEDS_PLANNER
            return TaskOutcome(TaskState.FAILED, NEEDS_PLANNER)
        return outcome_of(cloud.handle(text, parts.default_lang))

    return DelegatedTask(run, parts.stop_flag)


def _adopt_saved_mode(parts: ServiceParts) -> bool:
    """Adopt the mode the person has saved now; whether it is guide mode."""
    parts.live.guide.set("", parts.default_lang)
    return parts.live.guide.is_active()
