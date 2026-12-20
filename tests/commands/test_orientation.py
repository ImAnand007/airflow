from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest

from runtime import contextanswer
from runtime.snapshot import Element, Snapshot
from tests.routing.test_routing import Commands, RulesOnlySession, button


@pytest.fixture
def live() -> Iterator[Commands]:
    command = Commands()
    command.snapshot.app["name"] = "Orion"
    command.snapshot.window = "Taller de sonido"
    command.cloud = RulesOnlySession(command)
    try:
        yield command
    finally:
        command.close()


@pytest.mark.parametrize("text, code", [
    ("Donde estamos", "es"), ("¿Dónde estoy ahora mismo?", "es"),
    ("Decime en qué aplicación estamos", "es"), ("¿Qué ventana tengo abierta?", "es"),
    ("¿En qué programa estoy?", "es"), ("Where are we?", "en"),
    ("What app am I using?", "en"), ("Which window is active?", "en"),
    ("Où sommes-nous ?", "fr"), ("Onde estamos agora?", "pt"),
    ("Wo sind wir gerade?", "de"), ("Где мы?", "ru"),
])
def test_location_uses_current_metadata_even_without_controls(live: Commands, text: str, code: str) -> None:
    assert contextanswer.matches_request(text, code)
    live.update(text, code, quiet_ms=900)
    assert not live.fired and not live.drafter.calls
    result = live.finish(text, code)
    assert result.finished and not result.error and not result.cloud_calls and not result.brain_calls
    assert "Orion" in result.answer and "Taller de sonido" in result.answer
    assert not live.ex.lines


def test_identity_omits_text_controls_and_duplicate_title(live: Commands) -> None:
    live.snapshot.window = "Orion"
    live.snapshot.texts = ["Unexpected text"]
    live.snapshot.add([button("Open another app")])
    result = live.finish("¿Dónde estamos?", "es")
    assert result.answer == "Estás en Orion."
    assert not live.ex.lines


def test_field_values_must_not_leak_through_the_window_title(live: Commands) -> None:
    live.snapshot.add([Element(1, "AXTextField", "textfield", "Title", value="Taller de sonido")])
    result = live.finish("where am I", "en")
    assert "Orion" in result.answer and "Taller" not in result.answer


@pytest.mark.parametrize("fields", [
    {"app": {"name": "Mail", "bundle_id": "com.apple.mail"}},
    {"dialog": "sheet"}, {"scope": "popup"}, {"stats": {"error": "no window"}},
    {"elements": [Element(1, "AXTextField", "securefield", "Secret", secure=True)]},
    {"app": {"name": "Terminal", "bundle_id": "com.apple.Terminal"}},
])
def test_unsafe_read_never_reveals_a_title(fields: dict) -> None:
    snapshot = replace(Snapshot({"name": "Orion"}, window="Hidden title"), **fields)
    reply = contextanswer.answer("¿Dónde estamos?", "es", snapshot)
    assert "Hidden" not in reply and "Orion" not in reply


@pytest.mark.parametrize("text, code", [
    ("dónde está el reloj", "es"), ("dónde estamos con el presupuesto", "es"),
    ("en qué ciudad estoy", "es"), ("dónde estamos y abrí el correo", "es"),
    ("vamos al chat donde estamos trabajando", "es"), ("escribí dónde estamos", "es"),
    ("Where are we going?", "en"), ("where am I geographically", "en"),
    ("where are we on the project", "en"), ("what app should I use", "en"),
])
def test_other_places_tasks_or_objects_are_not_the_current_window(text: str, code: str) -> None:
    assert not contextanswer.matches_request(text, code)


def test_unrecognized_wording_can_use_local_semantics(live: Commands) -> None:
    class Encoder:
        cloud = False

        def similarities(self, command: str, labels: list[str]) -> list[float]:
            assert "Orion" not in labels and "Taller de sonido" not in labels
            return [.85] + [.1] * (len(labels) - 1)

    live.session.brain = Encoder()
    text = "qué programa me queda a la vista"
    assert not contextanswer.matches_request(text, "es")
    result = live.finish(text, "es")
    assert "Orion" in result.answer and not result.cloud_calls
    assert not live.ex.lines


def test_changed_window_prevents_a_stale_answer(live: Commands) -> None:
    class SwitchedWindow(RulesOnlySession):
        def attr_raw(self, handle: object, name: str) -> object:
            if name == "AXFocusedWindow":
                return "replacement"
            return super().attr_raw(handle, name)

    live.session = SwitchedWindow(live)
    result = live.finish("¿Dónde estamos?", "es")
    assert "Orion" not in result.answer and "Taller" not in result.answer
    assert "verificar" in result.answer and not live.ex.lines


@pytest.mark.parametrize("code, text", [
    ("bg", "Къде сме?"), ("cs", "Kde jsme?"), ("da", "Hvor er vi?"), ("de", "Wo sind wir?"),
    ("el", "Πού είμαστε;"), ("en", "Where are we?"), ("es", "¿Dónde estamos?"), ("et", "Kus me oleme?"),
    ("fi", "Missä olemme?"), ("fr", "Où sommes-nous ?"), ("hr", "Gdje smo?"), ("hu", "Hol vagyunk?"),
    ("it", "Dove siamo?"), ("lt", "Kur mes esame?"), ("lv", "Kur mēs esam?"), ("mt", "Fejn qegħdin?"),
    ("nl", "Waar zijn we?"), ("pl", "Gdzie jesteśmy?"), ("pt", "Onde estamos?"), ("ro", "Unde suntem?"),
    ("ru", "Где мы?"), ("sk", "Kde sme?"), ("sl", "Kje smo?"), ("sv", "Var är vi?"), ("uk", "Де ми?"),
])
def test_identity_across_language_packs(live: Commands, code: str, text: str) -> None:
    result = live.finish(text, code)
    assert "Orion" in result.answer and "Taller" in result.answer
    assert not live.ex.lines and not result.error and not result.cloud_calls


@pytest.mark.parametrize("text", ["what application could run this", "what is a window", "what app should I use"])
def test_semantic_similarity_alone_does_not_make_a_present_context(text: str) -> None:
    from runtime import orientation

    class Encoder:
        cloud = False

        def similarities(self, command: str, labels: list[str]) -> list[float]:
            return [.95] + [.1] * (len(labels) - 1)

    assert not orientation.inferred(text, "en", Encoder())
