from collections.abc import Iterator
from difflib import get_close_matches

import pytest

from runtime.fast import Router
from runtime.actions import Action
from runtime.executor import FAILED, Result
from runtime.snapshot import Snapshot
from tests.routing.test_routing import Commands, Recorder


def catalog() -> Router:
    """Include installed names which compete with sites or visible controls."""
    apps = {name.lower(): f"/{name}.app" for name in ("Mail", "Shortcuts", "Pages", "Paint", "Pints")}

    def resolve(name: str, cutoff: float, prefix: bool) -> tuple[str, str] | None:
        matches = get_close_matches(name, apps, n=1, cutoff=cutoff)
        return (apps[matches[0]], "fuzzy") if matches else None

    router = Router(apps_index=lambda: apps, apps_resolve=resolve)
    router.browser_path = lambda: None
    return router


@pytest.mark.parametrize(("text", "expected"), [
    ("abrí gemail", 'open_url "https://mail.google.com"'),
    ("abrí google mail", 'open_url "https://mail.google.com"'),
    ("abrí excalidraw", 'open_url "https://excalidraw.com"'),
    ("abrí Mail", 'open_app "Mail"'),
    ("abrí shorts", None),
    ("vamos a shorts", None),
    ("abrí paints", None),
])
def test_catalog_compares_sites_and_apps_together(text: str, expected: str | None) -> None:
    step, = catalog().parse(text, "es", final=True)
    assert step.line == expected


class Interpreter:
    cloud = False

    def __init__(self) -> None:
        self.comparisons: list[tuple[str, list[str]]] = []

    def similarities(self, text: str, labels: list[str]) -> list[float]:
        self.comparisons.append((text, labels))
        return [.88 if label.casefold() in text.casefold() else .1 for label in labels]

    def resolve_reference(self, text: str) -> str:
        return "RX 9070" if "RX 9070" in text else "NONE"


class ReviewedRecorder(Recorder):
    def run(self, action: Action, snap: Snapshot | None, lang_code: str, wait: bool = True) -> Result:
        if not self.review.allows(action, snap):
            return Result(FAILED, action.line())
        return super().run(action, snap, lang_code, wait)


@pytest.fixture
def assistant() -> Iterator[Commands]:
    live = Commands()
    live.ex = ReviewedRecorder(live)
    live.site = live.page = "https://www.youtube.com/"
    live.router = catalog()
    live.session.brain = Interpreter()
    live.snapshot.app["name"] = "Browser"
    try:
        yield live
    finally:
        live.close()


@pytest.mark.parametrize(("code", "text", "label"), [
    ("es", "vamos a shorts", "Shorts"),
    ("es", "quiero que vayamos a shorts", "Shorts"),
    ("en", "go to Paints", "Paints"),
    ("es", "abrí Gemail", "Gemail"),
])
def test_exact_navigation_precedes_an_approximate_launch(assistant: Commands, code: str, text: str, label: str) -> None:
    from tests.routing.test_visible import sidebar

    assistant.snapshot.add([sidebar("Home", 1), sidebar(label, 5)])
    assistant.finish(text, code)
    assert assistant.ex.lines == ["press #5"]
    assert assistant.session.brain.comparisons


def test_partial_never_opens_a_destination(assistant: Commands) -> None:
    for _ in range(2):
        assistant.update("abrí Mail", "es", quiet_ms=600)
    assistant._drain()
    assert assistant.ex.lines == []
    assistant.finish("abrí google mail", "es")
    assert assistant.ex.lines == ['open_url "https://mail.google.com"']


def test_prior_topic_can_ground_a_new_request(assistant: Commands) -> None:
    assistant.finish("buscá RX 9070", "es")
    assistant.start()
    assistant.finish("ahora buscame un video en youtube de eso", "es")
    assert len(assistant.ex.lines) == 2
    assert assistant.ex.lines[-1] == 'open_url "https://www.youtube.com/results?search_query=RX+9070"'


def test_read_only_conversation_can_supply_a_new_topic(assistant: Commands) -> None:
    from runtime.session import Report
    from tests.routing.test_routing import RulesOnlySession

    class Conversation(RulesOnlySession):
        def handle(self, transcript: str, lang: str, t0: float | None = None, **options: object) -> Report:
            return Report(lang=lang, transcript=transcript, finished=True)

    assistant.session = Conversation(assistant)
    assistant.session.brain = Interpreter()
    assistant.finish("Me compré una RX 9070", "es")
    assistant.start()
    assistant.finish("buscame un video sobre eso", "es")
    assert assistant.ex.lines == ['open_url "https://www.youtube.com/results?search_query=RX+9070"']


@pytest.mark.parametrize("name", ["Excalibrau", "Excalibrado", "Excalibrao"])
def test_a_distant_spelling_needs_semantic_agreement(assistant: Commands, name: str) -> None:
    class Agreement(Interpreter):
        def similarities(self, text: str, labels: list[str]) -> list[float]:
            return [.73 if label == "excalidraw" else .17 for label in labels]

    assistant.session.brain = Agreement()
    assistant.finish(f"abrí {name}", "es")
    assert assistant.ex.lines == ['open_url "https://excalidraw.com"']


def test_topic_survives_an_intervening_scroll(assistant: Commands) -> None:
    assistant.finish("buscá RX 9070", "es")
    assistant.start()
    assistant.finish("bajá", "es")
    assistant.start()
    assistant.finish("quiero un video en youtube de eso", "es")
    assert assistant.ex.lines[-1] == 'open_url "https://www.youtube.com/results?search_query=RX+9070"'


def test_a_failed_pin_still_leaves_the_follow_up_its_topic(assistant: Commands) -> None:
    assistant.ex.last_opened = "/Applications/Somewhere.app"

    assistant.finish("buscá RX 9070", "es")
    assistant.start()
    assistant.finish("ahora buscame un video en youtube de eso", "es")

    assert len(assistant.ex.lines) == 2
    assert assistant.ex.lines[-1] == 'open_url "https://www.youtube.com/results?search_query=RX+9070"'


def test_a_failed_pin_does_not_mark_the_opened_action_failed(assistant: Commands) -> None:
    assistant.ex.last_opened = "/Applications/Somewhere.app"

    report = assistant.finish("buscá RX 9070", "es")

    assert [action["status"] for action in report.actions] == ["done"]


def test_private_place_breaks_references(assistant: Commands) -> None:
    assistant.finish("buscá RX 9070", "es")
    assistant.start()
    assistant.page = "https://mail.google.com/"
    result = assistant.finish("buscá un video sobre eso", "es")
    assert result.answer and len(assistant.ex.lines) == 1


def test_model_veto_applies_to_the_actual_executor(assistant: Commands) -> None:
    from runtime.executor import Executor
    from tests.routing.test_routing import button

    executor = Executor(assistant.session.reader, dry_run=True)
    executor.review = assistant.review
    assistant.snapshot.add([button("North", 1), button("South", 2)])
    assistant.review.begin(assistant.session.brain, assistant.session.reader, "click North", "en")
    assistant.review.prepare(assistant.router.parse("click North", "en", final=True), assistant.router)
    result = executor.run(Action("press", target=2), assistant._read_fresh(), "en")
    assert result.status == FAILED and assistant.session.brain.comparisons


def test_cross_turn_reference_uses_current_id(assistant: Commands) -> None:
    from dataclasses import replace
    from tests.routing.test_visible import sidebar

    item = sidebar("Orion", 5)
    assistant.snapshot.add([item])
    assistant.finish("vamos a Orion", "es")
    assistant.start()
    assistant.snapshot = replace(assistant.snapshot, elements=[replace(item, id=8)])
    assistant.finish("copiá eso", "es")
    assert assistant.ex.lines == ["press #5", "copy #8"]


def test_changed_control_cannot_be_reused(assistant: Commands) -> None:
    from dataclasses import replace
    from tests.routing.test_visible import sidebar

    assistant.snapshot.add([sidebar("Orion", 5)])
    assistant.finish("vamos a Orion", "es")
    assistant.start()
    assistant.snapshot = replace(assistant.snapshot, elements=[sidebar("Orion", 5)])
    result = assistant.finish("copiá eso", "es")
    assert result.error and assistant.ex.lines == ["press #5"]


def test_conflicting_hearings_ask_instead_of_leaving_the_page(assistant: Commands) -> None:
    from runtime.hearing import check_destination
    from transcription.second import SecondOpinion

    second = SecondOpinion(assistant.router.understood, ["es"], whole=lambda chunks, code: "vamos a Forts")
    text = "vamos a Forbes"
    check_destination(assistant, second, [object()], text, "es", .72)
    report = assistant.finish(text, "es")
    assert not assistant.ex.lines and report.answer and not report.cloud_calls


def test_second_model_cannot_change_an_action(assistant: Commands) -> None:
    from runtime.hearing import check_destination
    from transcription.second import SecondOpinion

    second = SecondOpinion(assistant.router.understood, ["es"], whole=lambda chunks, code: "abrir Google Mail")
    text = "abrí Gmail"
    check_destination(assistant, second, [object()], text, "es", .63)
    assistant.finish(text, "es")
    assert assistant.ex.lines == ['open_url "https://mail.google.com"']


def test_every_language_stops_an_unbound_topic() -> None:
    from runtime import lang

    router = catalog()
    for code in lang.available():
        pack = lang.load(code).fast
        assert pack.get("search_references") and pack.get("reference_question") and pack.get("hearing_question"), code
        request = f'{pack["verbs"]["search"][0]} {pack["search_references"][0]}'
        step, = router.parse(request, code, final=True)
        assert not step.line and step.reference, (code, step)


def test_an_unknown_name_does_not_scroll_the_screen(assistant: Commands) -> None:
    from runtime.session import Report
    from tests.routing.test_routing import RulesOnlySession

    class Empty(RulesOnlySession):
        def handle(self, transcript: str, lang: str, t0: float | None = None, **options: object) -> Report:
            return Report(lang=lang, transcript=transcript, finished=True)

    assistant.session = Empty(assistant)
    assistant.session.brain = Interpreter()
    result = assistant.finish("vamos a forst", "es")
    assert not assistant.ex.lines and result.error


def test_empty_follow_up_never_reuses_an_expired_subject(assistant: Commands) -> None:
    from time import monotonic

    from runtime.turncontext import MAXIMUM_AGE, Focus

    assistant.review.history.remember(Focus(monotonic() - MAXIMUM_AGE, topic="telescope"))
    result = assistant.finish("search for a video about it", "en")
    assert result.answer and not assistant.ex.lines


def test_successfully_bound_subject_remains_available(assistant: Commands) -> None:
    assistant.finish("Me compré una RX 9070 y buscá un video sobre eso", "es")
    assistant.start()
    assistant.finish("buscá eso en Google", "es")
    assert len(assistant.ex.lines) == 2 and "google.com/search?q=RX+9070" in assistant.ex.lines[-1]


def test_secure_screen_does_not_create_a_topic(assistant: Commands) -> None:
    from tests.routing.test_routing import button

    field = button("Secret")
    field.secure = True
    assistant.snapshot.add([field])
    assistant.finish("buscá RX 9070", "es")
    assert assistant.review.history.select("", assistant.session.brain) is None
