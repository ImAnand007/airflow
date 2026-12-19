"""The core's side of the protocol with nothing real behind it.

A fake service, in-memory streams and no model, no microphone and no screen: the whole
conversation of a start, a typed request, a confirmation, a cancel, a settings change and a
handler that raises, plus the guarantee that only records reach standard output.
"""
import io
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime import server as server_module
from runtime import wire

ROOT = Path(__file__).resolve().parent.parent.parent
_END = object()


class Pipe:
    """The client's standard input: lines the test feeds, one at a time, until it ends."""

    def __init__(self):
        self._queue: queue.Queue = queue.Queue()

    def __iter__(self):
        return self

    def __next__(self) -> str:
        item = self._queue.get()
        if item is _END:
            raise StopIteration
        return item

    def feed(self, record: dict) -> None:
        self._queue.put(json.dumps(record))

    def feed_raw(self, text: str) -> None:
        self._queue.put(text)

    def end(self) -> None:
        self._queue.put(_END)


class Recording:
    """The core's standard output: the records it wrote, waitable from the test's thread."""

    def __init__(self):
        self._condition = threading.Condition()
        self._buffer = ""

    def write(self, text: str) -> int:
        with self._condition:
            self._buffer += text
            self._condition.notify_all()
        return len(text)

    def flush(self) -> None:
        pass

    def records(self) -> list:
        return [wire.decode(line) for line in self._lines()]

    def wait_for(self, predicate, timeout: float = 3.0):
        deadline = time.monotonic() + timeout
        with self._condition:
            while True:
                found = next((record for record in (wire.decode(line) for line in self._lines())
                              if predicate(record)), None)
                if found is not None:
                    return found
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(f"no matching record; got {self._buffer!r}")
                self._condition.wait(remaining)

    def _lines(self) -> list:
        with self._condition:
            raw = self._buffer
        return [line for line in raw.split("\n") if line]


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


# ------------------------------------------------------------------ hello
def test_hello_answers_ready_and_builds_nothing():
    built = []

    def factory(**kwargs):
        built.append(kwargs)
        raise AssertionError("hello must not build a service")

    settings = wire.Settings(language="es", activation="wake", hold_key="fn", cloud="off", account="none")
    accounts = wire.Accounts(claude=True, chatgpt=False, key=True)
    with Harness(factory, core_version="9.9.9", languages=("en", "es"), accounts=accounts,
                 settings=FakeSettings(settings)) as harness:
        harness.pipe.feed({"v": 1, "type": "hello", "client": "test", "client_version": "0"})

        ready = harness.records.wait_for(lambda r: isinstance(r, wire.Ready))

    assert ready == wire.Ready("9.9.9", settings, ("en", "es"), accounts)
    assert built == []


# ------------------------------------------------------------------ start and stop
def test_start_announces_loading_then_listens_and_stop_says_stopped():
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda r: r == wire.State("loading"))
        harness.records.wait_for(lambda r: r == wire.State("idle"))
        assert service.running and service.built

        harness.pipe.feed({"v": 1, "type": "stop"})
        harness.records.wait_for(lambda r: r == wire.State("stopped"))

    assert not service.running


# ------------------------------------------------------------------ a typed request
def say(text: str, lang: str | None = None) -> dict:
    record = {"v": 1, "type": "say", "text": text}
    if lang is not None:
        record["lang"] = lang
    return record


def test_a_typed_request_runs_through_the_command_life_cycle():
    service = FakeService()
    seen = []

    def on_finish(self, text, lang):
        seen.append((text, lang))
        self.emit("action", {"line": "open_app", "status": "done"})
        return SimpleNamespace(transcript=text, lang=lang)

    service.on_finish = on_finish
    with Harness(factory_for(service), detect_language=lambda text: "es") as harness:
        harness.pipe.feed(say("abrí la calculadora"))

        harness.records.wait_for(lambda r: isinstance(r, wire.Action))
        final = harness.records.wait_for(lambda r: isinstance(r, wire.Transcript) and r.final)

    assert seen == [("abrí la calculadora", "es")]
    assert final == wire.Transcript("abrí la calculadora", "es", True)


def test_an_action_event_carries_its_step_and_repetition_count() -> None:
    service = FakeService()

    def on_finish(self: FakeService, text: str, lang: str) -> SimpleNamespace:
        self.emit("action", {"line": "press", "status": "done", "step": 2, "of": 3, "count": 5})
        return SimpleNamespace(transcript=text, lang=lang)

    service.on_finish = on_finish
    with Harness(factory_for(service), detect_language=lambda text: "es") as harness:
        harness.pipe.feed(say("repetí el paso"))
        action = harness.records.wait_for(lambda r: isinstance(r, wire.Action) and r.count is not None)

    assert action == wire.Action("press", "done", step=2, of=3, count=5)


def test_the_language_of_a_typed_request_can_be_given():
    service = FakeService()
    seen = []
    service.on_finish = lambda self, text, lang: (seen.append(lang), SimpleNamespace(transcript=text, lang=lang))[1]
    with Harness(factory_for(service), detect_language=lambda text: "es") as harness:
        harness.pipe.feed(say("open the calculator", "en"))
        harness.records.wait_for(lambda r: isinstance(r, wire.Transcript) and r.final)

    assert seen == ["en"]


# ------------------------------------------------------------------ confirmation
def test_a_confirmation_answered_yes_is_carried_back_and_closed():
    service = FakeService()
    answers = []

    def on_finish(self, text, lang):
        answers.append(self.confirmer.ask("¿Mando el mensaje?", SimpleNamespace(kind="send"), lang))
        return SimpleNamespace(transcript=text, lang=lang)

    service.on_finish = on_finish
    with Harness(factory_for(service), detect_language=lambda text: "es", confirm_timeout=5.0) as harness:
        harness.pipe.feed(say("mandale el mensaje a ana"))
        request = harness.records.wait_for(lambda r: isinstance(r, wire.ConfirmRequest))

        assert request.question == "¿Mando el mensaje?" and request.risk == "send" and request.timeout_s == 5.0
        harness.pipe.feed({"v": 1, "type": "confirm_reply", "id": request.id, "accept": True})
        closed = harness.records.wait_for(lambda r: isinstance(r, wire.ConfirmClosed))
        service.live.finished.wait(2)

    assert answers == [True]
    assert closed == wire.ConfirmClosed(request.id, "answered")


def test_a_confirmation_nobody_answers_in_time_is_a_no():
    service = FakeService()
    answers = []

    def on_finish(self, text, lang):
        answers.append(self.confirmer.ask("¿Mando el mensaje?", SimpleNamespace(kind="send"), lang))
        return SimpleNamespace(transcript=text, lang=lang)

    service.on_finish = on_finish
    with Harness(factory_for(service), detect_language=lambda text: "es", confirm_timeout=0.15,
                 permissions=FakePermissions({})) as harness:
        harness.pipe.feed(say("mandale el mensaje a ana"))
        request = harness.records.wait_for(lambda r: isinstance(r, wire.ConfirmRequest))
        closed = harness.records.wait_for(lambda r: isinstance(r, wire.ConfirmClosed))

        # A reply that arrives after the question is over changes nothing.
        harness.pipe.feed({"v": 1, "type": "confirm_reply", "id": request.id, "accept": True})
        service.live.finished.wait(2)
        harness.pipe.feed({"v": 1, "type": "permissions_check"})
        harness.records.wait_for(lambda r: isinstance(r, wire.Permissions))

    assert answers == [False]
    assert closed == wire.ConfirmClosed(request.id, "timeout")


def test_a_confirmation_cut_by_the_client_leaving_is_cancelled():
    service = FakeService()
    answers = []

    def on_finish(self, text, lang):
        answers.append(self.confirmer.ask("¿Borro la nota?", SimpleNamespace(kind="delete"), lang))
        return SimpleNamespace(transcript=text, lang=lang)

    service.on_finish = on_finish
    with Harness(factory_for(service), detect_language=lambda text: "es", confirm_timeout=30.0) as harness:
        harness.pipe.feed(say("borrá la nota"))
        harness.records.wait_for(lambda r: isinstance(r, wire.ConfirmRequest))
        harness.pipe.end()
        harness.thread.join(3)

        cancelled = harness.records.wait_for(lambda r: isinstance(r, wire.ConfirmClosed))

    assert answers == [False]
    assert cancelled.reason == "cancelled"


# ------------------------------------------------------------------ cancel
def test_cancel_stops_the_request_being_carried_out():
    service = FakeService()

    def on_finish(self, text, lang):
        deadline = time.monotonic() + 2.0
        while not self.stop_flag.is_set() and time.monotonic() < deadline:
            time.sleep(0.005)
        return SimpleNamespace(transcript=text, lang=lang)

    service.on_finish = on_finish
    with Harness(factory_for(service), detect_language=lambda text: "es") as harness:
        harness.pipe.feed(say("abrí Safari"))
        service.live.started.wait(2)
        harness.pipe.feed({"v": 1, "type": "cancel"})
        harness.records.wait_for(lambda r: isinstance(r, wire.Transcript) and r.final)

    assert service.stop_flag.is_set()


# ------------------------------------------------------------------ settings
def test_settings_set_changes_are_stored_and_answered():
    store = FakeSettings(wire.Settings())
    with Harness(lambda **kwargs: FakeService(), settings=store) as harness:
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"activation": "wake", "language": "es"}})

        answer = harness.records.wait_for(lambda r: isinstance(r, wire.SettingsChanged))

    assert answer.settings.activation == "wake" and answer.settings.language == "es"
    assert store.settings.activation == "wake"


def test_settings_set_carries_the_look_switch_and_echoes_it():
    store = FakeSettings(wire.Settings())
    with Harness(lambda **kwargs: FakeService(), settings=store) as harness:
        harness.pipe.feed({"v": 1, "type": "settings_set", "changes": {"look": True}})

        answer = harness.records.wait_for(lambda r: isinstance(r, wire.SettingsChanged))

    assert answer.settings.look is True
    assert store.settings.look is True


# ------------------------------------------------------------------ permissions
def test_permissions_check_maps_the_four_checks():
    state = {"accessibility": True, "input_monitoring": False, "microphone": None, "screen_recording": True}
    with Harness(lambda **kwargs: FakeService(), permissions=FakePermissions(state)) as harness:
        harness.pipe.feed({"v": 1, "type": "permissions_check"})

        answer = harness.records.wait_for(lambda r: isinstance(r, wire.Permissions))

    assert answer == wire.Permissions(accessibility="granted", microphone="unknown",
                                      screen_recording="granted", automation="denied")


# ------------------------------------------------------------------ a handler that raises
def test_a_handler_that_raises_becomes_an_error_and_the_core_goes_on():
    class Angry(FakeService):
        def start(self):
            raise RuntimeError("the microphone is on fire")

    with Harness(lambda **kwargs: Angry(), permissions=FakePermissions({})) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        error = harness.records.wait_for(lambda r: isinstance(r, wire.Error))

        harness.pipe.feed({"v": 1, "type": "permissions_check"})
        harness.records.wait_for(lambda r: isinstance(r, wire.Permissions))

    assert error.fatal is False and "RuntimeError" in error.message
    assert "on fire" not in error.message


def test_a_line_that_cannot_be_decoded_is_logged_and_skipped():
    with Harness(lambda **kwargs: FakeService()) as harness:
        harness.pipe.feed_raw("this is not a record")
        harness.pipe.feed({"v": 1, "type": "quit"})

        bye = harness.records.wait_for(lambda r: isinstance(r, wire.Bye))

    assert bye is not None
    assert "cannot be decoded" in harness.errors.getvalue()
    assert "this is not a record" not in harness.errors.getvalue()


# ------------------------------------------------------------------ quit
def test_quit_answers_bye_and_stops():
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda r: isinstance(r, wire.State))
        harness.pipe.feed({"v": 1, "type": "quit"})
        harness.records.wait_for(lambda r: isinstance(r, wire.Bye))


# ------------------------------------------------------------------ marks over the screen
def test_the_bridge_sends_draws_notes_and_erase_as_overlay_records():
    sent = []
    bridge = server_module.OverlayBridge(sent.append)

    bridge.draw("arrow", [10, 20, 30, 40], "Exportar", ms=6000)
    bridge.note("Te escucho.", ms=5000)
    bridge.note("Está arriba a la derecha.", frame=[640, 52, 88, 28])
    bridge.erase()

    assert sent == [
        wire.Overlay("draw", frame=(10.0, 20.0, 30.0, 40.0), label="Exportar", shape="arrow", ms=6000.0),
        wire.Overlay("note", text="Te escucho.", ms=5000.0),
        wire.Overlay("note", text="Está arriba a la derecha.", frame=(640.0, 52.0, 88.0, 28.0)),
        wire.Overlay("clear"),
    ]


# --------------------------------------------------- only records on standard output
def test_a_print_inside_the_core_cannot_reach_the_record_stream():
    script = (
        "import io\n"
        "from runtime import server\n"
        "records = server.reserve_stdout()\n"
        "print('noise from inside the core')\n"
        "bad = lambda **kwargs: (_ for _ in ()).throw(AssertionError('no service'))\n"
        "server.Server(bad, io.StringIO('{\"v\":1,\"type\":\"quit\"}\\n'), records).serve()\n"
    )
    completed = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                               cwd=str(ROOT), env={**os.environ, "PYTHONPATH": str(ROOT)}, timeout=60)

    assert completed.returncode == 0
    assert completed.stdout == '{"v":1,"type":"bye"}\n'
    assert "noise from inside the core" in completed.stderr


# ------------------------------------------------------------------ the new settings
def test_the_three_switches_are_saved_and_read_back(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_SETTINGS", str(tmp_path / "settings.json"))
    store = server_module.SettingsStore()

    answer = store.apply(wire.Changes(background=True, show_targets=False, look=True))

    assert answer.background is True and answer.show_targets is False
    assert answer.look is True
    again = server_module.SettingsStore().read()
    assert again.background is True and again.look is True


def test_a_private_app_and_site_are_saved_and_answered_and_a_bad_value_is_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("FREEFALL_SETTINGS", str(tmp_path / "settings.json"))
    store = server_module.SettingsStore()
    with Harness(lambda **kwargs: FakeService(), settings=store) as harness:
        harness.pipe.feed({"v": 1, "type": "privacy_add", "kind": "site", "value": "Example.com"})
        answer = harness.records.wait_for(lambda r: isinstance(r, wire.SettingsChanged))
        assert answer.settings.private_sites == ("example.com",)

        harness.pipe.feed({"v": 1, "type": "privacy_remove", "kind": "site", "value": "example.com"})
        answer = harness.records.wait_for(
            lambda r: isinstance(r, wire.SettingsChanged) and not r.settings.private_sites)
        assert answer.settings.private_sites == ()

        harness.pipe.feed({"v": 1, "type": "privacy_add", "kind": "app", "value": "not an app"})
        error = harness.records.wait_for(lambda r: isinstance(r, wire.Error))
        assert "bundle id" in error.message and error.fatal is False

    assert store.read().private_apps == ()


def test_the_history_is_cleared_and_how_many_entries_went_is_answered():
    with Harness(lambda **kwargs: FakeService()) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda r: isinstance(r, wire.State))
        harness.pipe.feed({"v": 1, "type": "history_clear"})

        answer = harness.records.wait_for(lambda r: isinstance(r, wire.HistoryCleared))

    assert answer.entries == 5


def test_reading_the_users_file_again_is_asked_by_the_client(tmp_path, monkeypatch):
    from runtime import me
    path = tmp_path / "me.yaml"
    monkeypatch.setenv("FREEFALL_ME", str(path))
    path.write_text("name: Ada\n", encoding="utf-8")
    me.reload()
    assert me.profile()["name"] == "Ada"
    path.write_text("name: Grace\n", encoding="utf-8")
    with Harness(lambda **kwargs: FakeService()) as harness:
        harness.pipe.feed({"v": 1, "type": "profile_reload"})
        harness.pipe.feed({"v": 1, "type": "permissions_check"})
        harness.records.wait_for(lambda r: isinstance(r, wire.Permissions))

    assert me.profile()["name"] == "Grace"
    me.reload()


# ------------------------------------------------------------------ what the panel is told
def test_a_level_event_becomes_a_level_record():
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda r: isinstance(r, wire.State))
        service.emit("level", {"value": 0.42})

        answer = harness.records.wait_for(lambda r: isinstance(r, wire.Level))

    assert answer.value == pytest.approx(0.42)


def test_a_looked_event_becomes_a_looked_record_with_the_app_and_the_kind_of_picture():
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda r: isinstance(r, wire.State))
        service.emit("looked", {"app": "Google Chrome", "surface": True})

        answer = harness.records.wait_for(lambda r: isinstance(r, wire.Looked))

    assert answer == wire.Looked("Google Chrome", True)
    assert wire.decode(wire.encode(answer)) == answer


def test_an_action_carries_its_sentence_its_app_and_its_place_in_the_plan():
    service = FakeService()
    with Harness(factory_for(service)) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})
        harness.records.wait_for(lambda r: isinstance(r, wire.State))
        service.emit("action", {"line": "press", "status": "done", "description": "Apretando «Enviar»",
                                "app": "Mail", "step": 2, "of": 3})

        answer = harness.records.wait_for(lambda r: isinstance(r, wire.Action))

    assert (answer.description, answer.app, answer.step, answer.of) == ("Apretando «Enviar»", "Mail", 2, 3)


def test_a_state_says_when_the_front_is_private_and_when_work_goes_on_elsewhere():
    service = FakeService()
    with Harness(factory_for(service), presence=lambda: (True, "Google Chrome")) as harness:
        harness.pipe.feed({"v": 1, "type": "start"})

        answer = harness.records.wait_for(lambda r: isinstance(r, wire.State) and r.private)

    assert answer.private is True and answer.background == wire.Background("Google Chrome")
