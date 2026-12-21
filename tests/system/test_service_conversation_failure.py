from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

from runtime import preferences
from runtime.realtime.runner import ENDED_MESSAGES, Reason
from runtime.service import Service


class RefusedConversation(Service):
    def build(self) -> None:
        self._built = True

    def _conversation(self) -> None:
        self.warnings.append("unavailable")
        return None

    def _activation(self, live_mic: bool) -> None:
        self._halt.set()
        return None


class FailedRunner:
    def __init__(self) -> None:
        self._backend = SimpleNamespace(send_audio=lambda audio: None)
        self.reason = Reason.MICROPHONE
        self.on_started: Callable[[], None] | None = None

    def start(self) -> None:
        pass

    def wait(self) -> None:
        pass


class RefusedMicrophone(RefusedConversation):
    def _conversation(self) -> FailedRunner:
        return FailedRunner()


class StartedRunner:
    def __init__(self) -> None:
        self._backend = SimpleNamespace(send_audio=lambda audio: None)
        self.reason = Reason.STOPPED
        self.on_started: Callable[[], None] | None = None

    def start(self) -> None:
        if self.on_started is not None:
            self.on_started()

    def wait(self) -> None:
        pass


class StartedConversation(RefusedConversation):
    def _conversation(self) -> StartedRunner:
        return StartedRunner()


def test_a_refused_conversation_is_reported_before_falling_back(tmp_path: Path) -> None:
    events: list[tuple[str, dict]] = []
    preferences.save(preferences.Preferences(conversation="gemini"), str(tmp_path / "settings.json"))
    service = RefusedConversation(overlay=False, on_event=lambda kind, data: events.append((kind, data)))

    try:
        service._listen(None, False)
    finally:
        preferences.reset()

    assert ("conversation_failed", {"conversation": "gemini", "message": "unavailable"}) in events


def test_a_microphone_failure_disables_the_failed_conversation(tmp_path: Path) -> None:
    events: list[tuple[str, dict]] = []
    preferences.save(preferences.Preferences(conversation="openai"), str(tmp_path / "settings.json"))
    service = RefusedMicrophone(overlay=False, on_event=lambda kind, data: events.append((kind, data)))

    try:
        service._listen(None, False)
    finally:
        preferences.reset()

    assert ("conversation_failed", {"conversation": "openai", "message": ENDED_MESSAGES[Reason.MICROPHONE]}) in events
    assert not [event for event in events if event[0] == "conversation_started"]


def test_a_started_conversation_reports_that_it_started(tmp_path: Path) -> None:
    events: list[tuple[str, dict]] = []
    preferences.save(preferences.Preferences(conversation="gemini"), str(tmp_path / "settings.json"))
    service = StartedConversation(overlay=False, on_event=lambda kind, data: events.append((kind, data)))

    try:
        service._listen(None, False)
    finally:
        preferences.reset()

    assert ("conversation_started", {"conversation": "gemini"}) in events
