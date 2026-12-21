from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .service import Service


def run_conversation(service: Service) -> bool:
    """Run the selected conversation or report why the command loop must take over."""
    from .realtime.build import saved_conversation_backend
    from .realtime.runner import ENDED_MESSAGES, Reason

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
    send_audio = runner._backend.send_audio

    def send_if_listening(audio: bytes) -> None:
        with service._lock:
            if not service.is_set():
                send_audio(audio)

    runner._backend.send_audio = send_if_listening
    service._emit("state", {"value": "listening"})
    runner.start()
    runner.wait()
    if runner.reason not in (Reason.MICROPHONE, Reason.FAILED) or service.is_set():
        return True
    message = ENDED_MESSAGES[runner.reason]
    service.warnings.append(message)
    _failed(service, selected, message)
    return False


def _failed(service: Service, selected: str, message: str) -> None:
    service._emit("conversation_failed", {"conversation": selected, "message": message})
