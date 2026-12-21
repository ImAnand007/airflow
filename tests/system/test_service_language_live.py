import io
import threading
from types import SimpleNamespace

from runtime import wire
from runtime.server import Server
from runtime.service import Service
from tests.support.machine import capacity_policy
from tests.support.server_fakes import FakeSettings


class LanguageService(Service):
    def __init__(self) -> None:
        super().__init__(lang="es", overlay=False, dry_run=True)
        self.live = SimpleNamespace(router=SimpleNamespace(understood=lambda text, language: True))
        self.backend = "es"
        self.default_lang = "es"

    def build(self) -> None:
        self._built = True

    def _load_speech(self, language: str | None = None) -> str:
        return language or self.lang

    def _activation(self, live_mic: bool) -> None:
        self._halt.set()
        return None


def test_a_saved_language_change_reaches_the_next_listener() -> None:
    service = LanguageService()
    server = Server(lambda **kwargs: service, [], io.StringIO(),
                    settings=FakeSettings(wire.Settings(language="es")))
    server._service = service

    server._dispatch(wire.SettingsSet(wire.Changes(language="en")))
    with capacity_policy(32):
        service._listen(None, True)

    assert service.backend == "en"
    assert service.default_lang == "en"
    assert service.second.languages == ["en"]


def test_a_stop_during_language_loading_does_not_open_a_conversation() -> None:
    class BlockingLanguageService(LanguageService):
        def __init__(self) -> None:
            super().__init__()
            self.loading = threading.Event()
            self.resume = threading.Event()
            self.conversations = 0

        def _load_speech(self, language: str | None = None) -> str:
            self.loading.set()
            self.resume.wait(2)
            return language or self.lang

        def _conversation(self) -> None:
            self.conversations += 1
            return None

    service = BlockingLanguageService()
    service.request_language("en")
    thread = threading.Thread(target=service._listen, args=(None, False))
    thread.start()
    assert service.loading.wait(2)

    try:
        service._halt.set()
        service.resume.set()
        thread.join(2)
        assert not thread.is_alive()
        assert service.conversations == 0
    finally:
        service.resume.set()
        thread.join(2)
