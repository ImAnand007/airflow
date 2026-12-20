from __future__ import annotations

from types import SimpleNamespace

from runtime.realtime.build import (
    GEMINI_KEY, NO_KEY_MESSAGE, NO_MICROPHONE_MESSAGE, OPENAI_KEY, build, saved_conversation_backend,
)
from runtime.stopflag import StopFlag


class FakeSecrets:
    """A secret store that hands over the key it was given, and records what was asked for."""

    def __init__(self, key: str | None = None) -> None:
        self.key = key
        self.asked: list[str] = []

    def get(self, name: str) -> str | None:
        """The key this store was given, whoever asks."""
        self.asked.append(name)
        return self.key

    def store(self, name: str, value: str) -> bool:
        """Keep a key: nothing to store in a test."""
        return True


class FakePermissions:
    """Permission state that answers with what the test set, for every name."""

    def __init__(self, state: dict | None = None) -> None:
        self.state = state or {}

    def status(self, checks: dict | None = None) -> dict:
        """The permission state this test set."""
        return self.state

    def request(self, name: str, askers: dict | None = None) -> None:
        """Ask for nothing: a test never touches the Mac."""
        return None

    def settings_url(self, name: str) -> str:
        """No settings pane is opened by a test."""
        return ""


class FakeHost:
    """A host that knows no permission and holds no key, which is enough to see what build decides."""

    def __init__(self, key: str | None = None, permissions: dict | None = None) -> None:
        self.secrets = FakeSecrets(key)
        self.permissions = FakePermissions(permissions)


class FakeService:
    """A running service the conversation can be wired to, with nothing on the Mac behind it."""

    def __init__(self) -> None:
        self.reader = object()
        self.live = SimpleNamespace(ex=object(), session=SimpleNamespace(watches=None, brain=None))
        self.default_lang = "en"
        self.stop_flag = StopFlag()
        self.warnings: list[str] = []
        self.events: list[tuple[str, dict]] = []

    def _emit(self, kind: str, data: dict) -> None:
        self.events.append((kind, data))


def test_a_saved_setting_that_names_a_backend_is_taken() -> None:
    assert saved_conversation_backend(lambda: "openai") == "openai"


def test_a_saved_setting_that_names_no_backend_asks_for_none() -> None:
    assert saved_conversation_backend(lambda: "off") == ""


def test_a_saved_setting_that_is_unknown_asks_for_none() -> None:
    assert saved_conversation_backend(lambda: "something else") == ""


def test_a_setting_that_names_no_backend_builds_nothing() -> None:
    host = FakeHost(key="key")
    service = FakeService()

    runner = build("off", host, service)

    assert runner is None
    assert host.secrets.asked == []
    assert service.warnings == []


def test_a_missing_gemini_key_builds_nothing_and_warns() -> None:
    host = FakeHost()
    service = FakeService()

    runner = build("gemini", host, service)

    assert runner is None
    assert host.secrets.asked == [GEMINI_KEY]
    assert service.warnings == [NO_KEY_MESSAGE]


def test_a_missing_openai_key_builds_nothing_and_warns() -> None:
    host = FakeHost()
    service = FakeService()

    runner = build("openai", host, service)

    assert runner is None
    assert host.secrets.asked == [OPENAI_KEY]
    assert service.warnings == [NO_KEY_MESSAGE]


def test_a_denied_microphone_builds_nothing_and_warns() -> None:
    host = FakeHost(key="key", permissions={"microphone": False})
    service = FakeService()

    runner = build("gemini", host, service)

    assert runner is None
    assert service.warnings == [NO_MICROPHONE_MESSAGE]
