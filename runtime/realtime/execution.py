from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager
from typing import TYPE_CHECKING

from ..snapshot import Snapshot
from .jobs import QueuedTool, ToolCall, run_capture, run_tool
from .lease import ObservationLease
from .worker import WORKER_JOIN_TIMEOUT_IN_SECONDS, Worker

if TYPE_CHECKING:
    from .agent import LiveAgent


class LiveExecution:
    def __init__(self, agent: LiveAgent) -> None:
        self._agent = agent
        self.state_lock = threading.RLock()
        self.turn_lock = threading.RLock()
        self._observation = ObservationLease(agent._deps.observation)
        self._worker: Worker | None = None
        self._pending: list[str] = []
        self._capture_in_flight = False
        self._active_generation = threading.local()

    def enable_worker(self) -> None:
        """Create the bounded serial worker once the conversation starts driving the agent."""
        with self.state_lock:
            if self._worker is None:
                self._worker = Worker()

    @property
    def is_async(self) -> bool:
        """Whether screen work runs on the serial worker."""
        return self._worker is not None

    def has_mutation(self) -> bool:
        """Whether a mutating job is running or waiting on the worker."""
        worker = self._worker
        return worker is not None and worker.has_mutation()

    def is_busy(self) -> bool:
        """Whether the worker has a job running or queued."""
        worker = self._worker
        return worker is not None and worker.is_busy()

    def wait_idle(self, timeout_in_seconds: float) -> bool:
        """Wait until the worker has finished every job, or the timeout passes."""
        worker = self._worker
        if worker is None:
            return True

        return worker.wait_idle(timeout_in_seconds)

    def close(self, *, cancel: bool, timeout_in_seconds: float) -> None:
        """Finish or cancel the worker and close its thread."""
        worker = self._worker
        if worker is None:
            return
        if cancel:
            self.cancel()
        else:
            worker.wait_idle(timeout_in_seconds)
        with self.turn_lock:
            with self.state_lock:
                self._capture_in_flight = False
            worker.close(WORKER_JOIN_TIMEOUT_IN_SECONDS)

    def cancel(self) -> None:
        """Invalidate every pending and running job and clear queued work."""
        with self.turn_lock:
            with self.state_lock:
                self._capture_in_flight = False
                worker = self._worker
                if worker is not None:
                    worker.cancel()

    def clear_pending(self) -> None:
        """Forget pending tool calls so their late results are never answered."""
        with self.state_lock:
            self._pending.clear()

    def begin_pending(self, call_id: str) -> None:
        """Remember one tool call whose result is still running synchronously."""
        with self.state_lock:
            self._pending.append(call_id)

    def is_pending(self, call_id: str) -> bool:
        """Whether a tool call is still waiting for its answer."""
        with self.state_lock:
            return call_id in self._pending

    def answer_pending(self, result: str) -> None:
        """Answer every pending tool call once with the interruption result."""
        with self.state_lock:
            pending, self._pending = self._pending, []
            for call_id in pending:
                self._agent._backend.answer_tool(call_id, result)

    def deliver_result(self, call_id: str, result: str,
                       generation: int | None = None) -> bool:
        """Answer a pending tool call once, only while its generation is current."""
        with self.state_lock:
            if generation is not None and not self.is_current(generation):
                return False
            if call_id not in self._pending:
                return False

            self._pending.remove(call_id)
            self._agent._backend.answer_tool(call_id, result)

            return True

    def submit_tool(self, call_id: str, call: ToolCall, arguments: Mapping[str, object],
                    *, is_mutation: bool) -> bool:
        """Queue one screen tool call on the serial worker, or return False when full."""
        with self.state_lock:
            worker = self._worker
            if worker is None:
                return False

            generation = worker.generation()
            self._pending.append(call_id)
            job = QueuedTool(self._agent, call_id, call, arguments)
            accepted = worker.submit(
                lambda job_generation: run_tool(self, job, job_generation),
                is_mutation=is_mutation, expected_generation=generation)
            if not accepted:
                self._pending.remove(call_id)

            return accepted

    @contextmanager
    def output_turn(self) -> Iterator[None]:
        """Serialize one logical provider turn on the main conversation thread."""
        with self.turn_lock:
            self.begin_output_turn()
            try:
                yield
            finally:
                self.flush_output_turn()

    def begin_output_turn(self) -> None:
        """Tell a backend with explicit boundaries where a new output turn begins."""
        method = getattr(self._agent._backend, "begin_turn", None)
        if callable(method):
            method()

    def flush_output_turn(self) -> None:
        """Let the backend finish the logical output turn after its answers and picture."""
        if self._agent.is_closed:
            return
        method = getattr(self._agent._backend, "flush_turn", None)
        if callable(method):
            method()

    def send_picture_if_due(self) -> None:
        """Capture and send a changed window when the rate allows, inline or on the worker."""
        worker = self._worker
        if worker is None:
            self._send_picture_inline()
            return
        if worker.is_busy():
            return
        with self.state_lock:
            if self._agent.is_stopped() or self._capture_in_flight:
                return
            if self._agent._pacing.is_too_soon():
                return

            generation = worker.generation()
            self._capture_in_flight = True
            self._agent._pacing.note_capture()
        accepted = worker.submit(
            lambda job_generation: run_capture(self, self._agent, job_generation),
            expected_generation=generation)
        if not accepted:
            with self.state_lock:
                self._capture_in_flight = False

    def bind_observation(self, snapshot: Snapshot) -> None:
        """Bind a new snapshot to the observation."""
        if self._observation.bind(snapshot) is False:
            self._agent._state.expire_references()

    def observation_changed(self) -> bool:
        """Whether the observation has changed, or False when there is none."""
        return self._observation.has_changed()

    def clear_observation(self) -> None:
        """Clear the observation now, or defer it while the worker owns it."""
        self._observation.clear()

    def close_observation(self) -> None:
        """Clear the observation and its screen state once the conversation ends."""
        with self.state_lock:
            self._agent._snapshot = None
            self._agent._state.expire_references()
        self._observation.close()

    def mark_job(self, generation: int) -> None:
        """Remember on this worker thread which generation is running."""
        self._active_generation.value = generation

    def clear_job(self) -> None:
        """Forget the running job generation on this worker thread."""
        self._active_generation.value = None

    def observation_owned(self) -> AbstractContextManager[None]:
        """Give this worker thread exclusive ownership of the observation."""
        return self._observation.owned()

    def is_job_cancelled(self) -> bool:
        """Whether the job running on this worker thread no longer has a current generation."""
        generation = getattr(self._active_generation, "value", None)
        if generation is None:
            return False

        worker = self._worker
        return worker is None or not worker.is_current(generation)

    def is_current(self, generation: int) -> bool:
        worker = self._worker
        return worker is not None and worker.is_current(generation)

    def _send_picture_inline(self) -> None:
        agent = self._agent
        if agent.is_stopped() or agent._pacing.is_too_soon():
            return
        agent._pacing.note_capture()
        self._observation.mark_uncleared()
        picture = agent._deps.take_picture()
        if picture is None or agent.is_stopped() or not agent._pacing.should_send(picture):
            return
        agent._backend.send_picture(picture)
        agent._pacing.note_sent(picture)

    def reserve_capture(self, generation: int) -> bool:
        agent = self._agent
        with self.state_lock:
            if not self.is_current(generation) or agent.is_stopped():
                return False
            if self._capture_in_flight or agent._pacing.is_too_soon():
                return False
            self._capture_in_flight = True
            agent._pacing.note_capture()
            return True

    def capture_reserved(self, generation: int) -> bytes | None:
        agent = self._agent
        if not self._observation.begin_capture():
            return None
        with self.state_lock:
            if not self.is_current(generation) or agent.is_stopped():
                return None
        return agent._deps.take_picture()

    def release_capture(self) -> None:
        with self.state_lock:
            self._capture_in_flight = False

    def should_send_picture(self, picture: bytes) -> bool:
        with self.state_lock:
            if self._agent.is_stopped() or not self._agent._pacing.should_send(picture):
                return False
            return True

    def send_picture_locked(self, picture: bytes, generation: int) -> bool:
        with self.state_lock:
            if not self.is_current(generation) or self._agent.is_stopped():
                return False
            if not self._agent._pacing.should_send(picture):
                return False
            self._agent._backend.send_picture(picture)
            self._agent._pacing.note_sent(picture)
            return True
