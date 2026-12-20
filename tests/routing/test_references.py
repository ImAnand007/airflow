from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.routing.test_routing import Commands, RulesOnlySession


class SubjectModel:
    cloud = False

    def __init__(self, proposal: str) -> None:
        self.proposal = proposal
        self.requests: list[str] = []

    def resolve_reference(self, text: str) -> str:
        self.requests.append(text)
        return self.proposal


@pytest.fixture
def live() -> Iterator[Commands]:
    commands = Commands()
    commands.site = commands.page = None
    commands.cloud = RulesOnlySession(commands)
    try:
        yield commands
    finally:
        commands.close()


@pytest.mark.parametrize("code, text, proposal, url", [
    ("es", "Me compré una RX 9070 y quiero que me busques un video sobre eso",
     "encuentra un video sobre la RX 9070", "https://www.youtube.com/results?search_query=RX+9070"),
    ("es", "Me regalaron un telescopio, buscame un video sobre eso", "un telescopio",
     "https://www.youtube.com/results?search_query=telescopio"),
    ("es", "Estoy aprendiendo cerámica y buscá eso en Google", "cerámica",
     "https://www.google.com/search?q=cer%C3%A1mica"),
    ("en", "I bought a mountain bike and search for reviews of it", "mountain bike reviews",
     "https://www.google.com/search?q=reviews+of+mountain+bike"),
    ("en", "I bought a camera and find a video about it", "a video about a camera",
     "https://www.youtube.com/results?search_query=camera"),
])
def test_reference_is_bound_once_using_the_complete_final_request(
    live: Commands, code: str, text: str, proposal: str, url: str
) -> None:
    model = SubjectModel(proposal)
    live.session.brain = model
    for _ in range(2):
        live.update(text, code, quiet_ms=800)
    assert not model.requests and not live.ex.lines
    report = live.finish(text, code)
    assert live.ex.lines == [f'open_url "{url}"']
    assert model.requests == [text] and not report.cloud_calls and not report.error


@pytest.mark.parametrize("text, proposal", [
    ("buscame un video sobre eso", "something"),
    ("Me compré una tablet y un celular y buscá eso", "tablet"),
    ("Tengo una bicicleta y buscá un video sobre eso", "open_app Calendar"),
    ("Tengo una bicicleta y buscá eso", "eso"),
    ("Tengo una bicicleta y buscá eso", ""),
    ("Tengo una bicicleta y buscá eso en Gmail", "bicicleta"),
    ("Tengo mi contraseña y buscá eso", "contraseña"),
    ("Tengo una RX 9070 y buscá eso", "RX 9080"),
])
def test_unbound_ambiguous_and_private_targets_ask_instead(live: Commands, text: str, proposal: str) -> None:
    live.session.brain = SubjectModel(proposal)
    result = live.finish(text, "es")
    assert not live.ex.lines and result.answer and not result.cloud_calls


@pytest.mark.parametrize("code, text, query", [
    ("es", 'buscá un video sobre "eso"', "eso"),
    ("en", 'search for a video about "it"', "it"),
    ("es", "buscá un video sobre historia", "historia"),
])
def test_explicit_query_never_needs_a_model(live: Commands, code: str, text: str, query: str) -> None:
    model = SubjectModel("invented")
    live.session.brain = model
    live.finish(text, code)
    assert live.ex.lines == [f'open_url "https://www.youtube.com/results?search_query={query}"']
    assert not model.requests


def test_literal_reference_is_never_an_early_search(live: Commands) -> None:
    text = "buscá un video sobre eso y abrí notas"
    for _ in range(2):
        live.update(text, "es", quiet_ms=600)
    assert not live.ex.lines
    report = live.finish(text, "es")
    assert not live.ex.lines and report.answer


def test_no_model_keeps_unresolved_search_offline(live: Commands) -> None:
    result = live.finish("I bought a camera and find a video about it", "en")
    assert result.answer and not result.cloud_calls and not live.ex.lines


@pytest.mark.parametrize("verb, target, value", [
    ("open_url", None, "https://example.org/results?term=%65so"),
    ("type", 4, "eso"),
    ("paste", 4, "eso"),
])
def test_planner_cannot_submit_an_unresolved_search(verb: str, target: int | None, value: str) -> None:
    from runtime.actions import Action
    from runtime.answerrequest import AnswerRequest
    from runtime.snapshot import Element, Snapshot

    screen = Snapshot({}, elements=[Element(4, "AXTextField", "searchfield", "Find")])
    request = AnswerRequest("¿Podés buscar un video sobre eso?", "es")
    assert not request.allows(Action(verb, target=target, text=value), screen)
    assert request.allows(Action("open_url", text="https://example.org/results?term=camera"), screen)
    literal = AnswerRequest('Buscá un video sobre "eso"', "es")
    assert literal.allows(Action(verb, target=target, text=value), screen)


def test_model_action_syntax_is_not_a_subject(live: Commands) -> None:
    live.session.brain = SubjectModel('open_app "Camera"')
    result = live.finish("I just got a camera and find me a video about it", "en")
    assert not live.ex.lines and result.answer


def test_model_must_not_repeat_the_personal_preface(live: Commands) -> None:
    live.session.brain = SubjectModel("Me compré un telescopio")
    result = live.finish("Me compré un telescopio y buscá un video sobre eso", "es")
    assert all("compr" not in line for line in live.ex.lines)
    assert result.answer or live.ex.lines


@pytest.mark.parametrize("code, text, subject, query", [
    ("es", "Me compré una RX 9070 y buscá un video sobre esa placa", "RX 9070", "RX+9070"),
    ("en", "I bought a red kayak and find a video about that boat", "red kayak", "red+kayak"),
    ("pt", "Comprei uma bicicleta e pesquisa isso", "bicicleta", "bicicleta"),
    ("it", "Ho comprato un pianoforte e cerca questo", "pianoforte", "pianoforte"),
    ("fr", "Je viens de recevoir un vélo et cherche ça", "vélo", "v%C3%A9lo"),
])
def test_model_binds_references_outside_the_original_phrasing(
    live: Commands, code: str, text: str, subject: str, query: str
) -> None:
    live.session.brain = SubjectModel(subject)
    report = live.finish(text, code)
    assert len(live.ex.lines) == 1 and live.ex.lines[0].endswith(f'={query}"')
    assert not report.cloud_calls


def test_no_reference_when_the_title_contains_a_pronoun(live: Commands) -> None:
    model = SubjectModel("something")
    live.session.brain = model
    live.finish('search for a video about "That Thing You Do"', "en")
    assert not model.requests and live.ex.lines[0].endswith('=That+Thing+You+Do"')
