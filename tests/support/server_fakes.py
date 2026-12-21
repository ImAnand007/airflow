import threading
from types import SimpleNamespace

from runtime import wire


class FakeStopFlag:
    def __init__(self):
        self._event = threading.Event()

    def set(self):
        self._event.set()

    def clear(self):
        self._event.clear()

    def is_set(self) -> bool:
        return self._event.is_set()


class FakeLive:
    def __init__(self, service):
        self.service = service
        self.deliberate = False
        self.started = threading.Event()
        self.finished = threading.Event()

    def start(self):
        pass

    def speech_started(self):
        self.service.emit("state", {"value": "listening"})

    def finish(self, text: str, lang: str):
        self.started.set()
        try:
            return self.service.on_finish(self.service, text, lang)
        finally:
            self.finished.set()

    def clear_history(self) -> int:
        return 5


class FakeService:
    """The pieces of runtime.service.Service the server uses, wired to the test."""

    def __init__(self):
        self.stop_flag = FakeStopFlag()
        self.warnings: list[str] = []
        self.live = FakeLive(self)
        self.is_running = False
        self.built = False
        self.restarts = 0
        self.on_event = None
        self.confirmer = None
        self.overlay = None
        self.language = None

    def configure(self, **kwargs):
        self.on_event = kwargs.get("on_event")
        self.confirmer = kwargs.get("confirm")
        self.overlay = kwargs.get("overlay")
        self.language = kwargs.get("lang")

    def emit(self, kind, data):
        if self.on_event is not None:
            self.on_event(kind, data)

    def build(self):
        self.built = True

    def start(self):
        self.built = True
        self.is_running = True
        self.emit("state", {"value": "idle"})

    def stop(self):
        self.is_running = False
        self.emit("state", {"value": "idle"})

    def restart(self) -> None:
        """Record a restart while the fake listener is running."""
        if self.is_running:
            self.restarts += 1

    def close(self):
        self.is_running = False

    @property
    def running(self) -> bool:
        return self.is_running

    def on_finish(self, service, text, lang):
        service.emit("action", {"line": "open_app", "status": "done"})
        return SimpleNamespace(transcript=text, lang=lang)


class FakeSettings:
    def __init__(self, settings: wire.Settings):
        self.settings = settings

    def read(self) -> wire.Settings:
        return self.settings

    def apply(self, changes: wire.Changes) -> wire.Settings:
        values = {name: getattr(self.settings, name) for name in wire.SETTINGS_FIELDS}
        for name in wire.SETTINGS_FIELDS:
            if getattr(changes, name) is not None:
                values[name] = getattr(changes, name)
        self.settings = wire.Settings(**values)
        return self.settings


class FakePermissions:
    def __init__(self, state: dict):
        self.state = state

    def status(self) -> dict:
        return dict(self.state)


def factory_for(service):
    def factory(**kwargs):
        service.configure(**kwargs)
        return service

    return factory
