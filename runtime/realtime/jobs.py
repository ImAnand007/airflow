from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from . import settings
if TYPE_CHECKING:
    from .agent import LiveAgent
    from .execution import LiveExecution

ToolCall = Callable[["LiveAgent", Mapping[str, object]], str]


def run_tool(execution: LiveExecution, agent: LiveAgent, call_id: str, call: ToolCall,
             arguments: Mapping[str, object], generation: int) -> None:
    """Run one screen tool call on the worker and deliver its answer and eligible picture."""
    execution.mark_job(generation)
    reserved = False
    try:
        with execution.observation_owned():
            if not execution.is_current(generation):
                return
            if agent.is_stopped():
                result = settings.result("interrupted")
            else:
                result = agent._run_tool_call(call, arguments)
            if not execution.is_current(generation):
                return

            reserved = execution.reserve_capture(generation)
            picture = execution.capture_reserved(generation) if reserved else None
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
        if not execution.is_current(generation):
            agent._state.after_action()
        execution.clear_job()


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
