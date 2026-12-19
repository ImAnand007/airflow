import io
import threading

from runtime import server as server_module
from runtime import wire
from tests.support.server_fakes import FakePermissions, FakeSettings
from tests.support.server_streams import Pipe, Recording


class Harness:
    def __init__(self, factory, **kwargs):
        self.pipe = Pipe()
        self.records = Recording()
        self.errors = io.StringIO()
        kwargs.setdefault("settings", FakeSettings(wire.Settings()))
        kwargs.setdefault("permissions", FakePermissions({}))
        self.server = server_module.Server(factory, self.pipe, self.records,
                                           error_writer=self.errors, **kwargs)
        self.thread = threading.Thread(target=self.server.serve, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.pipe.end()
        self.thread.join(3)
        assert not self.thread.is_alive()


def say(text: str, lang: str | None = None) -> dict:
    record = {"v": 1, "type": "say", "text": text}
    if lang is not None:
        record["lang"] = lang
    return record
