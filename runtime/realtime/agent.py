from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from ..actions import Action, ParseError
from ..judge.enums import QuestionKind
from ..judge.schema import Evidence, Judge, Question
from ..recall.access import untrusted
from ..result import FAILED, Result
from ..snapshot import Projection, Snapshot
from ..stopflag import StopFlag
from . import lines, settings
from .bargein import BargeIn, is_stop_phrase
from .batches import BatchGuards, LineBatch
from .enums import EventKind
from .messages import task_message
from .pacing import Pacing
from .resolver import Found, Resolver
from .schema import AudioOut, RealtimeBackend, RealtimeEvent, RealtimeError
from .task import TaskRunner

MINIMUM_YES_PROBABILITY = 0.5


@dataclass(frozen=True)
class LiveDeps:
    """Everything the agent reaches the Mac and the model through, injected by the owner."""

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
        self._bargein_revision: int | None = None
        self._interrupt_count = 0
        self.is_closed = False
        self.failures: list[str] = []

    def step(self, timeout_in_seconds: float) -> None:
        """Poll the backend once, handle every event, and send a picture when it is due."""
        if self.is_closed:
            return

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

    def forget_barge_in(self) -> None:
        """Clear only the stop belonging to a finished barge-in."""
        revision, self._bargein_revision = self._bargein_revision, None
        if revision is not None and not self._deps.task.is_running():
            self._deps.stop_flag.clear_if_current(revision)

    def _parse(self, raw: str, reference: Callable[[str], Found | None] | None = None) -> Action | None:
        """One tool line as an action, raising when it cannot be resolved or parsed."""
        try:
            return lines.parse(raw, self._resolve_description, reference or self._reference)
        except (lines.ReferenceError, ParseError) as error:
            self.failures.append(str(error))
            raise

    def _perform_mark(self, raw: str, action: Action) -> Result | None:
        """Show one annotation line and expire the current screen references."""
        if not lines.is_annotation(action):
            return Result(FAILED, action.line(), f"{action.verb} is not an annotation line")
        try:
            return self._deps.mark([raw])
        finally:
            self._after_action()

    def run(self, action: Action) -> Result:
        """Run one action through the injected executor and note that the screen may have changed."""
        result = self._deps.run(action)
        self._after_action()

        return result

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
            self.is_closed = True
        elif event.kind == EventKind.CLOSED:
            self.is_closed = True

    def _tool_call(self, event: RealtimeEvent) -> None:
        self._consume_screen_change()
        if event.tool in ("act", "mark") and self.is_stopped():
            self._backend.answer_tool(event.call_id, settings.result("interrupted"))
            return
        if event.tool in ("act", "mark") and self._deps.task.is_running():
            result = f"{settings.result('failed')}: {task_message(self._language, 'busy')}"
            self._backend.answer_tool(event.call_id, result)
            return

        handler = _HANDLERS.get(event.tool)
        if handler is None:
            self._backend.answer_tool(event.call_id, settings.result("failed"))
            return

        self._pending.append(event.call_id)
        try:
            with untrusted():
                result = handler(self, event.arguments)
        except (RealtimeError, KeyError, TypeError, ValueError) as error:
            result = f"{settings.result('failed')}: {error}"

        if event.call_id in self._pending:
            self._pending.remove(event.call_id)
            self._backend.answer_tool(event.call_id, result)

    def _answer_pending(self, result: str) -> None:
        pending, self._pending = self._pending, []
        for call_id in pending:
            self._backend.answer_tool(call_id, result)

    def _after_action(self) -> None:
        self._snapshot = None
        self._revision += 1

    def _consume_screen_change(self) -> None:
        if self._deps.task.consume_screen_change():
            self._after_action()

    def _screen(self) -> Snapshot:
        self._consume_screen_change()
        if self._deps.task.is_running():
            self._snapshot = None
        if self._snapshot is None:
            self._snapshot = self._deps.read_screen()
            self._revision += 1
        return self._snapshot

    def _resolve_description(self, description: str) -> Found | None:
        return self._resolver.find(description, self._screen())

    def _reference(self, token: str) -> Found | None:
        self._consume_screen_change()
        stored = self._references.get(token)
        if stored is None or stored[1] != self._revision:
            return None
        return stored[0]

    def _remember(self, found: Found) -> str:
        self._reference_count += 1
        token = f"t{self._reference_count}"
        self._references[token] = (found, self._revision)
        return token

    def _send_picture_if_due(self) -> None:
        if self._pacing.is_too_soon():
            return

        self._pacing.note_capture()
        picture = self._deps.take_picture()
        if picture is None:
            return

        if not self._pacing.should_send(picture):
            return

        self._backend.send_picture(picture)
        self._pacing.note_sent(picture)


def _act(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    raw_lines = lines.requested_lines(arguments)
    if not raw_lines:
        return settings.result("done" if raw_lines is not None else "failed")

    guards = BatchGuards(is_stopped=agent.is_stopped, is_guided=agent._deps.is_guided)
    outcome = LineBatch(agent._parse, lambda _raw, action: agent.run(action), guards).run(raw_lines)
    if outcome.executed == 0 and outcome.result == settings.result("done"):
        return settings.result("failed")

    return outcome.result


def _find(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    found = agent._resolve_description(str(arguments.get("target") or ""))
    if found is None:
        return settings.result("not_found")
    return agent._remember(found)


def _check(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    question = str(arguments.get("question") or "")
    if not question:
        return settings.result("failed")
    snapshot = agent._screen()
    evidence = Evidence(text=snapshot.render(Projection()))
    asked = Question(name="screen", kind=QuestionKind.PREDICATE, instructions=question)
    answers = agent._deps.judge.decide([asked], evidence, settings.judge_timeout_seconds())
    if not answers:
        return settings.result("failed")
    return settings.result("yes" if (answers[0].probability or 0.0) >= MINIMUM_YES_PROBABILITY else "no")


def _say(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    text = str(arguments.get("text") or "")
    if text:
        agent._deps.show(text)
    return settings.result("done")


def _mark(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    guards = BatchGuards(is_stopped=agent.is_stopped, is_guided=agent._deps.is_guided)
    batch = LineBatch(lambda raw: agent._parse(raw, lambda token: None), agent._perform_mark, guards)

    return batch.run(lines.requested_lines(arguments)).result


def _task(agent: LiveAgent, arguments: Mapping[str, object]) -> str:
    operation = str(arguments.get("operation") or "")
    if operation == "delegate":
        if agent.is_stopped():
            return settings.result("interrupted")
        if agent._deps.is_guided():
            return settings.result("failed")
        text = arguments.get("text")
        if not isinstance(text, str) or not text.strip():
            return settings.result("failed")
        return agent._deps.task.start(text.strip())
    if operation == "stop":
        return agent._deps.task.stop()
    if operation == "status":
        return agent._deps.task.status()
    return settings.result("failed")


_HANDLERS: dict[str, Callable[[LiveAgent, Mapping[str, object]], str]] = {
    "act": _act,
    "find": _find,
    "check": _check,
    "say": _say,
    "mark": _mark,
    "task": _task,
}
