from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ..actions import Action, ParseError
from ..judge.schema import Judge
from ..recall.access import untrusted
from ..result import STOPPED, Result
from ..snapshot import Snapshot
from ..stopflag import StopFlag
from . import lines, settings
from .bargein import BargeIn, is_stop_phrase
from .batches import annotation_failure
from .calls import TOOL_CALLS
from .enums import EventKind
from .execution import LiveExecution
from .messages import task_message
from .observing import Observation
from .pacing import Pacing
from .resolver import Found, Resolver
from .schema import AudioOut, RealtimeBackend, RealtimeEvent, RealtimeError
from .state import ScreenState
from .task import TaskRunner

ASYNC_TOOLS = frozenset({"act", "mark", "find", "check"})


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
        self._execution = LiveExecution(self)
        self._state = ScreenState(self)
        self._bargein = BargeIn(backend, deps.audio_out, deps.stop_flag, self._answer_pending,
                                settings.result("interrupted"))
        self._snapshot: Snapshot | None = None
        self._revision = 0
        self._references: dict[str, tuple[Found, int]] = {}
        self._reference_count = 0
        self._bargein_revision: int | None = None
        self.retiring: Callable[[], bool] = lambda: False
        self.is_closed = False
        self.failures: list[str] = []

    def enable_worker(self) -> None:
        """Drive screen work and captures on the bounded serial worker."""
        self._execution.enable_worker()

    def wait_for_worker(self, timeout_in_seconds: float) -> bool:
        """Wait until queued and running worker jobs finish, at most the timeout."""
        return self._execution.wait_idle(timeout_in_seconds)

    def close_worker(self, *, cancel: bool, timeout_in_seconds: float) -> None:
        """Close the worker, cancelling its jobs immediately or letting them drain."""
        self._execution.close(cancel=cancel, timeout_in_seconds=timeout_in_seconds)

    def step(self, timeout_in_seconds: float) -> None:
        """Poll the backend once, handle every event, and send a picture when it is due."""
        if self.is_closed:
            return

        self._state.consume_screen_change()
        if self._deps.task.is_running() and self._deps.is_guided():
            self.stop_task()

        events = self._backend.poll(timeout_in_seconds)
        if self.retiring():
            self._terminated()
            return
        terminal = next((event for event in events if event.kind in (EventKind.CLOSED, EventKind.FAILED)), None)
        if terminal is not None:
            self._handle(terminal)
            return

        with self._execution.output_turn():
            interrupted = any(self._is_interruption(event) for event in events)
            for event in events:
                if interrupted and self._is_interruption(event):
                    self._barged_in()
            for event in events:
                if interrupted and (self._is_interruption(event) or event.kind == EventKind.AUDIO):
                    continue
                self._handle(event)
            self._execution.send_picture_if_due()

    def is_stopped(self) -> bool:
        """Whether the user talked over the reply, or stopped the action in progress."""
        return self._deps.stop_flag.is_set() or self._execution.is_job_cancelled()

    def is_holding_barge_in_stop(self) -> bool:
        """Whether the set stop belongs to a barge-in and not a newer stop key."""
        revision = self._bargein_revision
        return (revision is not None and self._deps.stop_flag.is_set()
                and self._deps.stop_flag.revision() == revision)

    def interrupt(self) -> None:
        """The user talked over the reply: cancel it, go silent and stop the action at once."""
        self._barged_in()

    def _barged_in(self) -> None:
        """The user talked over the reply: cancel it, go silent and stop the long task too."""
        with self._execution.turn_lock:
            if self.retiring():
                return
            self._execution.cancel()
            self.stop_task()
            revision = self._deps.stop_flag.revision()
            was_stopped = self._deps.stop_flag.is_set()
            self._bargein.speech_started()
            owns_previous_stop = not was_stopped or self._bargein_revision == revision
            if owns_previous_stop and self._deps.stop_flag.revision() == revision + 1:
                self._bargein_revision = revision + 1
            self._state.after_action()

    def stop_task(self) -> str:
        """Stop the delegated task, holding its stop like a barge-in's while the task winds down."""
        with self._execution.turn_lock:
            answer = self._deps.task.stop()
            held = self._deps.task.held_stop_revision()
            if held is not None:
                self._bargein_revision = held

            return answer

    def forget_barge_in(self) -> None:
        """Clear only the stop belonging to a finished barge-in."""
        with self._execution.turn_lock:
            revision = self._bargein_revision
            if revision is None:
                return
            if self._deps.task.is_running() or self._execution.is_busy():
                return
            self._bargein_revision = None
            self._deps.stop_flag.clear_if_current(revision)

    def close_observation(self) -> None:
        """Clear the observation and its screen state once, when the conversation ends."""
        with self._execution.turn_lock:
            self._execution.close_observation()

    def _parse(self, raw: str, reference: Callable[[str], Found | None] | None = None) -> Action | None:
        """One tool line as an action, raising when it cannot be resolved or parsed."""
        try:
            return lines.parse(raw, self._state.resolve_description, reference or self._state.reference)
        except (lines.ReferenceError, ParseError) as error:
            self.failures.append(str(error))
            raise

    def _fresh_screen(self) -> Snapshot:
        return self._state.fresh_screen()

    def _find_fresh(self, description: str) -> str | None:
        return self._state.find_fresh(description)

    def _perform_mark(self, raw: str, action: Action) -> Result | None:
        """Show one annotation line and expire the current screen references."""
        if (failure := annotation_failure(action)) is not None:
            return failure
        if self.is_stopped():
            return Result(STOPPED, action.line())
        try:
            return self._deps.mark([raw])
        finally:
            self._state.after_action()

    def run(self, action: Action) -> Result:
        """Run one action through the injected executor and note that the screen may have changed."""
        if self._execution.is_job_cancelled():
            return Result(STOPPED, action.line())
        try:
            return self._deps.run(action)
        finally:
            self._state.after_action()

    def _run_tool_call(self, call: Callable[[LiveAgent, Mapping[str, object]], str],
                       arguments: Mapping[str, object]) -> str:
        try:
            with untrusted():
                return call(self, arguments)
        except (RealtimeError, KeyError, TypeError, ValueError) as error:
            return settings.with_detail("failed", str(error))
        except Exception:  # noqa: BLE001  unexpected tool failures answer failed without raw detail
            return settings.result("failed")

    def _handle(self, event: RealtimeEvent) -> None:
        if event.kind == EventKind.SPEECH_STARTED:
            was_playing = getattr(self._backend, "speech_was_playing", lambda event: False)
            if was_playing(event):
                self._barged_in()
        elif event.kind == EventKind.HEARD:
            if is_stop_phrase(event.text):
                self._barged_in()
        elif event.kind == EventKind.AUDIO:
            if not self.is_stopped() or (self.is_holding_barge_in_stop()
                                         and not self._execution.is_busy()):
                self._deps.audio_out.play(event.audio, self._backend.output_rate)
        elif event.kind == EventKind.TOOL_CALL:
            self._tool_call(event)
        elif event.kind == EventKind.FAILED:
            self.failures.append(event.text)
            self._terminated()
        elif event.kind == EventKind.CLOSED:
            self._terminated()

    def _is_interruption(self, event: RealtimeEvent) -> bool:
        if event.kind == EventKind.HEARD:
            return is_stop_phrase(event.text)
        if event.kind == EventKind.SPEECH_STARTED:
            was_playing = getattr(self._backend, "speech_was_playing", lambda event: False)
            return bool(was_playing(event))
        return False

    def _terminated(self) -> None:
        with self._execution.turn_lock:
            self.is_closed = True
            self._execution.cancel()
            self._execution.clear_pending()
            self._state.after_action()

    def _tool_call(self, event: RealtimeEvent) -> None:
        self._state.consume_screen_change()
        if event.tool != "task" and self.is_stopped():
            self._backend.answer_tool(event.call_id, settings.result("interrupted"))
            return
        if event.tool in ("act", "mark") and self._deps.task.is_running():
            result = settings.with_detail("failed", task_message(self._language, "busy"))
            self._backend.answer_tool(event.call_id, result)
            return
        if _is_delegate(event) and self._execution.has_mutation():
            result = settings.with_detail("failed", task_message(self._language, "busy"))
            self._backend.answer_tool(event.call_id, result)
            return

        call = TOOL_CALLS.get(event.tool)
        if call is None:
            self._backend.answer_tool(event.call_id, settings.result("failed"))
            return
        if self._execution.is_async and event.tool in ASYNC_TOOLS:
            if not self._execution.submit_tool(event.call_id, call, event.arguments,
                                               is_mutation=event.tool in ("act", "mark")):
                self._backend.answer_tool(event.call_id, settings.result("failed"))
            return

        self._execution.begin_pending(event.call_id)
        result = self._run_tool_call(call, event.arguments)
        self._execution.deliver_result(event.call_id, result)

    def _answer_pending(self, result: str) -> None:
        self._execution.answer_pending(result)


def _is_delegate(event: RealtimeEvent) -> bool:
    return event.tool == "task" and str(event.arguments.get("operation") or "") == "delegate"
