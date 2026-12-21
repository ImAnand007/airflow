from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from ..actions import Action, ParseError
from ..judge.schema import Judge
from ..recall.access import untrusted
from ..result import Result
from ..snapshot import Snapshot
from ..stopflag import StopFlag
from . import lines, settings
from .bargein import BargeIn, is_stop_phrase
from .batches import annotation_failure
from .calls import TOOL_CALLS
from .enums import EventKind
from .messages import task_message
from .observing import Observation
from .pacing import Pacing
from .resolver import Found, Resolver
from .schema import AudioOut, RealtimeBackend, RealtimeEvent, RealtimeError
from .task import TaskRunner


@dataclass(frozen=True)
class LiveDeps:
    read_screen: Callable[[], Snapshot]
    take_picture: Callable[[], bytes | None]
    run: Callable[[Action], Result]
    judge: Judge
    show: Callable[[str], None]
    mark: Callable[[Sequence[str]], Result | None]
    task: TaskRunner
    is_guided: Callable[[], bool]
    audio_out: AudioOut
    stop_flag: StopFlag
    observation: Observation | None = None


class LiveAgent:
    def __init__(self, backend: RealtimeBackend, deps: LiveDeps, resolver: Resolver | None = None,
                 language: str = "en") -> None:
        self._backend = backend
        self._deps = deps
        self._language = language
        self._resolver = resolver if resolver is not None else Resolver(take_picture=deps.take_picture)
        self._pacing = Pacing(settings.picture_minimum_gap_seconds())
        self._bargein = BargeIn(backend, deps.audio_out, deps.stop_flag, self._answer_pending,
                                settings.result("interrupted"))
        self._snapshot: Snapshot | None = None
        self._revision = 0
        self._references: dict[str, tuple[Found, int]] = {}
        self._reference_count = 0
        self._pending: list[str] = []
        self._observation = deps.observation
        self._observation_cleared = False
        self._bargein_revision: int | None = None
        self._interrupt_count = 0
        self.is_closed = False
        self.failures: list[str] = []

    def step(self, timeout_in_seconds: float) -> None:
        """Poll the backend once, handle every event, and send a picture when it is due."""
        if self.is_closed:
            return

        self._consume_screen_change()
        if self._deps.task.is_running() and self._deps.is_guided():
            self._deps.task.stop()

        events = self._backend.poll(timeout_in_seconds)
        terminal = next((event for event in events if event.kind in (EventKind.CLOSED, EventKind.FAILED)), None)
        if terminal is not None:
            self._handle(terminal)
            return

        interrupt_count = self._interrupt_count
        for event in events:
            if event.kind == EventKind.AUDIO and self._interrupt_count != interrupt_count:
                continue
            self._handle(event)
        self._send_picture_if_due()

    def is_stopped(self) -> bool:
        """Whether the user talked over the reply, or stopped the action in progress."""
        return self._deps.stop_flag.is_set()

    def interrupt(self) -> None:
        """The user talked over the reply: cancel it, go silent and stop the action at once."""
        self._barged_in()

    def _barged_in(self) -> None:
        """The user talked over the reply: cancel it, go silent and stop the long task too."""
        self._interrupt_count += 1
        self._deps.task.stop()
        revision = self._deps.stop_flag.revision()
        was_stopped = self._deps.stop_flag.is_set()
        self._bargein.speech_started()
        owns_previous_stop = not was_stopped or self._bargein_revision == revision
        if owns_previous_stop and self._deps.stop_flag.revision() == revision + 1:
            self._bargein_revision = revision + 1
        self._after_action()

    def forget_barge_in(self) -> None:
        """Clear only the stop belonging to a finished barge-in."""
        revision, self._bargein_revision = self._bargein_revision, None
        if revision is not None and not self._deps.task.is_running():
            self._deps.stop_flag.clear_if_current(revision)

    def close_observation(self) -> None:
        """Clear the observation and its screen state once, when the conversation ends."""
        observation, self._observation = self._observation, None
        self._snapshot = None
        self._expire_references()
        if observation is not None and not self._observation_cleared:
            observation.clear()
        self._observation_cleared = True

    def _parse(self, raw: str, reference: Callable[[str], Found | None] | None = None) -> Action | None:
        """One tool line as an action, raising when it cannot be resolved or parsed."""
        try:
            return lines.parse(raw, self._resolve_description, reference or self._reference)
        except (lines.ReferenceError, ParseError) as error:
            self.failures.append(str(error))
            raise

    def _perform_mark(self, raw: str, action: Action) -> Result | None:
        """Show one annotation line and expire the current screen references."""
        if (failure := annotation_failure(action)) is not None:
            return failure
        try:
            return self._deps.mark([raw])
        finally:
            self._after_action()

    def run(self, action: Action) -> Result:
        """Run one action through the injected executor and note that the screen may have changed."""
        try:
            return self._deps.run(action)
        finally:
            self._after_action()

    def _handle(self, event: RealtimeEvent) -> None:
        if event.kind == EventKind.SPEECH_STARTED:
            was_playing = getattr(self._backend, "speech_was_playing", lambda event: False)
            if was_playing(event):
                self._barged_in()
        elif event.kind == EventKind.HEARD:
            if is_stop_phrase(event.text):
                self._barged_in()
        elif event.kind == EventKind.AUDIO:
            self._deps.audio_out.play(event.audio, self._backend.output_rate)
        elif event.kind == EventKind.TOOL_CALL:
            self._tool_call(event)
        elif event.kind == EventKind.FAILED:
            self.failures.append(event.text)
            self._terminated()
        elif event.kind == EventKind.CLOSED:
            self._terminated()

    def _terminated(self) -> None:
        self.is_closed = True
        self._after_action()

    def _tool_call(self, event: RealtimeEvent) -> None:
        self._consume_screen_change()
        if event.tool in ("act", "mark") and self.is_stopped():
            self._backend.answer_tool(event.call_id, settings.result("interrupted"))
            return
        if event.tool in ("act", "mark") and self._deps.task.is_running():
            result = settings.with_detail("failed", task_message(self._language, "busy"))
            self._backend.answer_tool(event.call_id, result)
            return

        call = TOOL_CALLS.get(event.tool)
        if call is None:
            self._backend.answer_tool(event.call_id, settings.result("failed"))
            return

        self._pending.append(event.call_id)
        try:
            with untrusted():
                result = call(self, event.arguments)
        except (RealtimeError, KeyError, TypeError, ValueError) as error:
            result = settings.with_detail("failed", str(error))

        if event.call_id in self._pending:
            self._pending.remove(event.call_id)
            self._backend.answer_tool(event.call_id, result)

    def _answer_pending(self, result: str) -> None:
        pending, self._pending = self._pending, []
        for call_id in pending:
            self._backend.answer_tool(call_id, result)

    def _after_action(self) -> None:
        self._snapshot = None
        self._expire_references()
        self._clear_observation()

    def _expire_references(self) -> None:
        self._revision += 1
        self._references.clear()

    def _clear_observation(self) -> None:
        if self._observation is None or self._observation_cleared:
            return
        self._observation_cleared = True
        self._observation.clear()

    def _bind_observation(self, snapshot: Snapshot) -> None:
        if self._observation is not None:
            if self._observation.bind(snapshot) is False:
                self._expire_references()
            self._observation_cleared = False

    def _consume_screen_change(self) -> bool:
        if not self._deps.task.consume_screen_change():
            return False
        self._after_action()
        return True

    def _read_and_advance(self) -> Snapshot:
        snapshot = self._deps.read_screen()
        self._revision += 1
        self._snapshot = snapshot
        self._bind_observation(snapshot)
        return snapshot

    def _screen(self) -> Snapshot:
        self._consume_screen_change()
        if self._deps.task.is_running():
            self._snapshot = None
        if self._snapshot is None:
            return self._read_and_advance()
        return self._snapshot

    def _fresh_screen(self) -> Snapshot:
        """Read the screen anew for find or check, expiring stale targets on external change."""
        self._consume_screen_change()
        if self._observation is not None and self._observation.has_changed() and self._snapshot is not None:
            self._after_action()
        if self._deps.task.is_running():
            self._snapshot = None
        if self._snapshot is None:
            return self._read_and_advance()

        snapshot = self._deps.read_screen()
        if _snapshot_differs(self._snapshot, snapshot):
            self._expire_references()
        self._snapshot = snapshot
        self._bind_observation(snapshot)
        return snapshot

    def _locate(self, description: str, snapshot: Snapshot) -> Found | None:
        found = self._resolver.find(description, snapshot)
        if self._consume_screen_change():
            return None
        return found

    def _resolve_description(self, description: str) -> Found | None:
        return self._locate(description, self._screen())

    def _resolve_fresh_description(self, description: str) -> Found | None:
        return self._locate(description, self._fresh_screen())

    def _reference(self, token: str) -> Found | None:
        self._consume_screen_change()
        stored = self._references.get(token)
        if stored is None or stored[1] != self._revision:
            return None
        if self._consume_screen_change():
            return None
        return stored[0]

    def _remember(self, found: Found) -> str:
        self._reference_count += 1
        token = f"t{self._reference_count}"
        self._references[token] = (found, self._revision)
        return token

    def _send_picture_if_due(self) -> None:
        if self.is_stopped() or self._pacing.is_too_soon():
            return

        self._pacing.note_capture()
        self._observation_cleared = False
        picture = self._deps.take_picture()
        if picture is None or self.is_stopped() or not self._pacing.should_send(picture):
            return

        self._backend.send_picture(picture)
        self._pacing.note_sent(picture)


def _snapshot_differs(before: Snapshot, after: Snapshot) -> bool:
    return replace(before, taken=0.0, stats={}) != replace(after, taken=0.0, stats={})
