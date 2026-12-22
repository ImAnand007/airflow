from __future__ import annotations

import sys
from typing import Protocol

from .audio import MicrophoneUnavailable

ACTIVATION_ERROR_MESSAGE = (
    "the key to talk could not be watched. Allow Freefall in "
    "System Settings > Privacy & Security > Input Monitoring, then start again"
)
MICROPHONE_ERROR_MESSAGE = (
    "the microphone could not be opened. Allow Freefall in "
    "System Settings > Privacy & Security > Microphone, then start again"
)
ACTIVATION_STOP_DIAGNOSTIC = "the activation watcher could not be stopped"


class ActivationUnavailable(PermissionError):
    pass


class ListenerStopping(RuntimeError):
    pass


class StoppableActivation(Protocol):
    def stop(self) -> None: ...


def activation_lost(activation: object | None) -> bool:
    """Whether an activation watcher reported that it can no longer watch the key.

    Args:
        activation: Activation watcher, or None for a recording.

    Returns:
        True when the watcher lost its key.
    """
    return bool(getattr(activation, "lost", False))


def refuse_activation() -> ActivationUnavailable:
    """Create the sanitized refusal for a listener whose activation watcher cannot run.

    Returns:
        A refusal with the actionable setup guidance.
    """
    return ActivationUnavailable(ACTIVATION_ERROR_MESSAGE)


def refuse_microphone() -> MicrophoneUnavailable:
    """Create the sanitized refusal for a listener whose microphone cannot be opened.

    Returns:
        A microphone failure with the actionable setup guidance.
    """
    return MicrophoneUnavailable(MICROPHONE_ERROR_MESSAGE)


def stop_activation(activation: StoppableActivation) -> None:
    """Stop a partial or finished activation without hiding the activation result.

    Args:
        activation: Watcher to stop.
    """
    try:
        activation.stop()
    except Exception as error:  # noqa: BLE001  cleanup must not hide the activation failure
        _report_activation_stop_failure(error)


def _report_activation_stop_failure(error: BaseException) -> None:
    try:
        print(f"warning: {ACTIVATION_STOP_DIAGNOSTIC}: {type(error).__name__}",
              file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001  a diagnostic must not hide the activation failure
        return
