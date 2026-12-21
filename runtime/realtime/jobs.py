from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import settings

if TYPE_CHECKING:
    from .agent import LiveAgent
    from .execution import LiveExecution

ToolCall = Callable[["LiveAgent", Mapping[str, object]], str]


@dataclass(frozen=True)
class QueuedTool:
    agent: LiveAgent
    call_id: str
    call: ToolCall
    arguments: Mapping[str, object]


def run_tool(execution: LiveExecution, job: QueuedTool, generation: int) -> None:
    """Run one screen tool call on the worker and deliver its answer and eligible picture."""
    execution.mark_job(generation)
    try:
        try:
            with job.agent._deps.stop_flag.cancel_when(execution.is_job_cancelled):
                _work_tool(execution, job, generation)
        except Exception:  # noqa: BLE001  an unexpected job failure must answer its pending call
            _deliver_failure(execution, job.call_id, generation)
    finally:
        if not execution.is_current(generation):
            job.agent._state.after_action()
        execution.clear_job()


def _work_tool(execution: LiveExecution, job: QueuedTool, generation: int) -> None:
    agent, call_id = job.agent, job.call_id
    reserved = False
    try:
        with execution.observation_owned():
            if not execution.is_current(generation):
                return
            if agent.is_stopped():
                result = settings.result("interrupted")
            else:
                result = agent._run_tool_call(job.call, job.arguments)
            if not execution.is_current(generation):
                return

            reserved = execution.reserve_capture(generation)
            picture = _capture_picture(execution, generation) if reserved else None
            with execution.turn_lock:
                if not execution.is_current(generation) or not execution.is_pending(call_id):
                    return
                execution.begin_output_turn()
                delivered = execution.deliver_result(call_id, result, generation)
                if delivered and picture is not None:
                    execution.send_picture_locked(picture, generation)
                execution.flush_output_turn()
    finally:
        if reserved:
            execution.release_capture()


def _capture_picture(execution: LiveExecution, generation: int) -> bytes | None:
    try:
        return execution.capture_reserved(generation)
    except Exception:  # noqa: BLE001  a failed picture capture must not lose the tool answer
        return None


def _deliver_failure(execution: LiveExecution, call_id: str, generation: int) -> None:
    if not execution.is_current(generation):
        return
    with execution.turn_lock:
        if not execution.is_current(generation) or not execution.is_pending(call_id):
            return
        execution.begin_output_turn()
        execution.deliver_result(call_id, settings.result("failed"), generation)
        execution.flush_output_turn()


def run_capture(execution: LiveExecution, agent: LiveAgent, generation: int) -> None:
    """Capture one changed window on the worker and send it inside its own output turn."""
    execution.mark_job(generation)
    try:
        with execution.observation_owned():
            if not execution.is_current(generation):
                return
            picture = execution.capture_reserved(generation)
            if picture is None:
                return
            with execution.turn_lock:
                if not execution.is_current(generation) or not execution.should_send_picture(picture):
                    return
                execution.begin_output_turn()
                execution.send_picture_locked(picture, generation)
                execution.flush_output_turn()
    finally:
        execution.release_capture()
        if not execution.is_current(generation):
            agent._state.after_action()
        execution.clear_job()
