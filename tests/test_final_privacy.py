"""Final transcripts hide secrets, placeholders and secure input on every route, with fakes only."""
from __future__ import annotations

import io
from types import SimpleNamespace

from runtime import server as server_module
from runtime import wire
from runtime.service import HIDDEN_TEXT, Service


class FakeSettings:
    def read(self) -> wire.Settings:
        return wire.Settings()


class FakeStopFlag:
    def clear(self) -> None:
        pass


class FakeLive:
    def __init__(self, report: object) -> None:
        self.report = report

    def start(self) -> None:
        pass

    def speech_started(self) -> None:
        pass

    def finish(self, text: str, lang: str) -> object:
        return self.report


class FakeService:
    def __init__(self, report: object, *, secure: bool = False) -> None:
        self.stop_flag = FakeStopFlag()
        self.warnings: list[str] = []
        self.live = FakeLive(report)
        self.built = False
        self.secure = secure

    def _secure(self) -> bool:
        return self.secure

    def build(self) -> None:
        self.built = True


def make_server(service: FakeService, **kwargs: object) -> tuple[server_module.Server, io.StringIO]:
    writer = io.StringIO()
    server = server_module.Server(lambda **_: service, [], writer, settings=FakeSettings(), **kwargs)
    server._service = service
    return server, writer


def records(writer: io.StringIO) -> list:
    return [wire.decode(line) for line in writer.getvalue().splitlines() if line]


def test_a_manual_final_transcript_hides_a_spoken_password() -> None:
    report = SimpleNamespace(transcript="la contraseña es {secret.1} y nada más", lang="es")
    server, writer = make_server(FakeService(report))

    server._run_command("la contraseña es hunter2 y nada más", "es")

    assert records(writer) == [
        wire.Transcript("la contraseña es " + HIDDEN_TEXT + " y nada más", "es", True)]
    assert "hunter2" not in writer.getvalue() and "{secret." not in writer.getvalue()


def test_a_manual_final_transcript_masks_a_report_that_still_holds_the_password() -> None:
    report = SimpleNamespace(transcript="the password is hunter2", lang="en")
    server, writer = make_server(FakeService(report))

    server._run_command("the password is hunter2", "en")

    assert records(writer) == [wire.Transcript("the password is " + HIDDEN_TEXT, "en", True)]
    assert "hunter2" not in writer.getvalue()


def test_a_manual_final_transcript_hides_a_secret_placeholder_without_a_secret_word() -> None:
    report = SimpleNamespace(transcript="abrí {secret.1}", lang="es")
    server, writer = make_server(FakeService(report))

    server._run_command("abrí {secret.1}", "es")

    assert records(writer) == [wire.Transcript("abrí " + HIDDEN_TEXT, "es", True)]
    assert "{secret." not in writer.getvalue()


def test_a_manual_final_transcript_is_hidden_while_secure_input_is_active() -> None:
    report = SimpleNamespace(transcript="abrí notas", lang="es")
    server, writer = make_server(FakeService(report, secure=True))

    server._run_command("abrí notas", "es")

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]


def test_a_manual_final_transcript_is_hidden_when_the_injected_secure_probe_is_active() -> None:
    report = SimpleNamespace(transcript="abrí notas", lang="es")
    server, writer = make_server(FakeService(report), secure_input=lambda: True)

    server._run_command("abrí notas", "es")

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]


def test_a_manual_final_transcript_is_hidden_when_the_secure_probe_fails() -> None:
    class UnreadableSecureService(FakeService):
        def _secure(self) -> bool:
            raise RuntimeError("the secure probe is unavailable")

    report = SimpleNamespace(transcript="abrí notas", lang="es")
    server, writer = make_server(UnreadableSecureService(report))

    server._run_command("abrí notas", "es")

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]


def test_a_voice_final_transcript_hides_a_secret_placeholder() -> None:
    report = SimpleNamespace(transcript="la contraseña es {secret.1}", lang="es")
    server, writer = make_server(FakeService(report))

    server._on_event("report", {"report": report})

    assert records(writer) == [wire.Transcript("la contraseña es " + HIDDEN_TEXT, "es", True)]
    assert "{secret." not in writer.getvalue()


def test_a_voice_final_transcript_is_hidden_while_secure_input_is_active() -> None:
    report = SimpleNamespace(transcript="abrí notas", lang="es")
    server, writer = make_server(FakeService(report, secure=True))

    server._on_event("report", {"report": report})

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]


def test_an_empty_report_transcript_does_not_fall_back_to_the_raw_command() -> None:
    report = SimpleNamespace(transcript="", lang="es")
    server, writer = make_server(FakeService(report))

    server._run_command("la contraseña es hunter2", "es")

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]
    assert "hunter2" not in writer.getvalue()


def test_a_missing_report_transcript_does_not_fall_back_to_the_raw_command() -> None:
    report = SimpleNamespace(lang="es")
    server, writer = make_server(FakeService(report))

    server._run_command("la contraseña es hunter2", "es")

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]
    assert "hunter2" not in writer.getvalue()


def test_a_non_string_report_transcript_does_not_fall_back_to_the_raw_command() -> None:
    report = SimpleNamespace(transcript=None, lang="es")
    server, writer = make_server(FakeService(report))

    server._run_command("la contraseña es hunter2", "es")

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]
    assert "hunter2" not in writer.getvalue()


def test_a_missing_report_transcript_on_the_voice_route_stays_hidden() -> None:
    report = SimpleNamespace(lang="es")
    server, writer = make_server(FakeService(report))

    server._on_event("report", {"report": report})

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]


def test_a_non_string_report_transcript_on_the_voice_route_stays_hidden() -> None:
    report = SimpleNamespace(transcript=7, lang="es")
    server, writer = make_server(FakeService(report))

    server._on_event("report", {"report": report})

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "es", True)]


def test_a_final_transcript_whose_masking_fails_is_hidden_and_keeps_its_language() -> None:
    report = SimpleNamespace(transcript="the password is hunter2", lang="zz")
    server, writer = make_server(FakeService(report))

    server._run_command("the password is hunter2", "zz")

    assert records(writer) == [wire.Transcript(HIDDEN_TEXT, "zz", True)]
    assert "hunter2" not in writer.getvalue()


def test_a_normal_manual_final_transcript_keeps_its_text_language_and_final_flag() -> None:
    report = SimpleNamespace(transcript="abrí la calculadora", lang="es")
    server, writer = make_server(FakeService(report))

    server._run_command("abrí la calculadora", "es")

    assert records(writer) == [wire.Transcript("abrí la calculadora", "es", True)]


def test_a_normal_voice_final_transcript_keeps_its_text_language_and_final_flag() -> None:
    report = SimpleNamespace(transcript="abrí la calculadora", lang="es")
    server, writer = make_server(FakeService(report))

    server._on_event("report", {"report": report})

    assert records(writer) == [wire.Transcript("abrí la calculadora", "es", True)]


def test_a_hidden_placeholder_cannot_be_repeated_as_a_typed_command() -> None:
    report = SimpleNamespace(transcript="", lang="en")
    server, _writer = make_server(FakeService(report), detect_language=lambda _: "en")

    server._say(wire.Say(HIDDEN_TEXT))
    server._say(wire.Say("la contraseña es " + HIDDEN_TEXT))

    assert server._say_jobs.empty()


def test_a_normal_typed_command_is_still_queued() -> None:
    report = SimpleNamespace(transcript="", lang="en")
    server, _writer = make_server(FakeService(report), detect_language=lambda _: "en")

    server._say(wire.Say("abrí notas"))

    assert not server._say_jobs.empty()


class QuietService(Service):
    @staticmethod
    def _secure() -> bool:
        return False


def test_a_partial_transcript_hides_an_existing_secret_placeholder() -> None:
    events: list[tuple[str, dict]] = []
    service = QuietService(overlay=False, on_event=lambda kind, data: events.append((kind, dict(data))))

    service._emit("transcript", {"text": "abrí {secret.1}", "lang": "es"})

    assert events == [("transcript", {"text": "abrí " + HIDDEN_TEXT, "lang": "es"})]
