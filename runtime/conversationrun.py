from __future__ import annotations

from typing import TYPE_CHECKING

from .relaunch import carry_restart_past_task

if TYPE_CHECKING:
    from .service import Service


def run_conversation(service: Service) -> bool:
    """Run the selected conversation or report why the command loop must take over."""
    from .realtime.build import saved_conversation_backend
    from .realtime.runner import ENDED_MESSAGES, SESSION_FAILED_MESSAGE, Reason

    selected = saved_conversation_backend()
    warning_count = len(service.warnings)
    runner = service._conversation()
    if runner is None:
        if len(service.warnings) > warning_count and not service.is_set():
            _failed(service, selected, service.warnings[-1])
        return False
    if service.is_set():
        runner._backend.ended(None)
        return True
    runner._stop = service
    runner.retiring = lambda: _is_service_stopping(service)
    send_audio = runner._backend.send_audio
    agent = getattr(runner, "_agent", None)
    if hasattr(agent, "retiring"):
        agent.retiring = runner.retiring
    holds_barge_in = getattr(agent, "is_holding_barge_in_stop", None)
    if callable(holds_barge_in):
        service._outlives_stop = holds_barge_in

    def can_stream() -> bool:
        if _is_service_stopping(service):
            return False
        return not service.is_set() or (callable(holds_barge_in) and holds_barge_in())

    def send_if_listening(audio: bytes) -> None:
        with service._lock:
            if can_stream():
                send_audio(audio)

    if hasattr(runner._backend, "can_stream"):
        runner._backend.can_stream = can_stream
    runner._backend.send_audio = send_if_listening
    runner.on_started = lambda: service._emit("conversation_started", {"conversation": selected})
    service._emit("state", {"value": "listening"})
    runner.start()
    runner.wait()
    service._outlives_stop = lambda: False
    if _is_service_stopping(service):
        carry_restart_past_task(service, getattr(runner, "_task", None))
    _close_player(service)
    if runner.reason == Reason.STOPPED or service.is_set():
        return True
    message = ENDED_MESSAGES.get(runner.reason, SESSION_FAILED_MESSAGE)
    service.warnings.append(message)
    _failed(service, selected, message)
    return False


def _close_player(service: Service) -> None:
    """Silence the reply still queued and give the output device back."""
    player = getattr(service, "audio_out", None)
    if player is not None:
        service.audio_out = None
        player.stop()


def _is_service_stopping(service: Service) -> bool:
    halt = getattr(service, "_halt", None)
    stopped = getattr(service, "_stopped", None)
    return bool((halt is not None and halt.is_set()) or (stopped is not None and stopped.is_set()))


def _failed(service: Service, selected: str, message: str) -> None:
    service._emit("conversation_failed", {"conversation": selected, "message": message})
