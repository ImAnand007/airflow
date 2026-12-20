import pytest

from tests.routing.test_destinations import Interpreter, assistant as assistant
from tests.routing.test_routing import Commands


def test_older_subject_can_be_recalled_and_then_reused(assistant: Commands) -> None:
    for request in ("buscá cámara térmica", "buscá kayak", "buscá un video sobre esa cámara", "buscá eso"):
        assistant.finish(request, "es")
        assistant.start()
    assert len(assistant.ex.lines) == 4
    assert all("termica" in line or "t%C3%A9rmica" in line for line in assistant.ex.lines[-2:])


def test_a_navigation_does_not_replace_the_spoken_subject(assistant: Commands) -> None:
    for request in ("search for telescopes", "open Spotify", "search for a video about it"):
        assistant.finish(request, "en")
        assistant.start()
    assert len(assistant.ex.lines) == 3 and "telescopes" in assistant.ex.lines[-1]


def test_a_description_can_match_an_older_subject_across_languages(assistant: Commands) -> None:
    class Semantic(Interpreter):
        def similarities(self, text: str, labels: list[str]) -> list[float]:
            if text == "instrument":
                return [.85 if "guitarra" in label else .2 for label in labels]
            return super().similarities(text, labels)

    assistant.session.brain = Semantic()
    for request in ("buscá guitarra española", "buscá bicicleta"):
        assistant.finish(request, "es")
        assistant.start()
    assistant.finish("search for a video about that instrument", "en")
    assert "guitarra" in assistant.ex.lines[-1]


@pytest.mark.parametrize("topic", ["mountain bike", "road bike"])
def test_ambiguous_history_needs_clarification(assistant: Commands, topic: str) -> None:
    for request in (f"search for {topic}", "search for racing bike"):
        assistant.finish(request, "en")
        assistant.start()
    report = assistant.finish("search for a video about that bike", "en")
    assert report.answer and len(assistant.ex.lines) == 2


def test_reset_and_private_context_clear_every_topic(assistant: Commands) -> None:
    for request in ("buscá bicicleta", "buscá kayak"):
        assistant.finish(request, "es")
        assistant.start()
    assistant.review.clear()
    result = assistant.finish("buscá un video sobre esa bicicleta", "es")
    assert result.answer and len(assistant.ex.lines) == 2


def test_expiration_is_independent_of_recall_order() -> None:
    from runtime.topic_history import TopicHistory
    from runtime.turncontext import MAXIMUM_AGE, Focus

    now = 100.0
    history = TopicHistory(lambda: now)
    first = Focus(now, topic="old telescope")
    history.remember(first)
    now += 10
    history.remember(Focus(now, topic="new bicycle"))
    history.remember(first)
    now += MAXIMUM_AGE - 10
    assert history.select("telescope", Interpreter()) is None
    assert history.select("", Interpreter()).topic == "new bicycle"


def test_history_evicts_the_oldest_unique_subject() -> None:
    from runtime.topic_history import MAXIMUM_TOPICS, TopicHistory
    from runtime.turncontext import Focus

    history = TopicHistory(lambda: 100.0)
    for index in range(MAXIMUM_TOPICS + 1):
        history.remember(Focus(100, topic=f"object {index}"))
    assert history.select("object 0", Interpreter()) is None
    assert history.select("object 1", Interpreter()).topic == "object 1"


@pytest.mark.parametrize("scores", [[.7, .69], [float("nan"), .99], [.90], [.23, .22]])
def test_weak_or_invalid_scores_cannot_choose_a_topic(scores: list[float]) -> None:
    from runtime.topic_history import TopicHistory
    from runtime.turncontext import Focus

    class Encoder:
        def similarities(self, command: str, labels: list[str]) -> list[float]:
            return scores

    history = TopicHistory(lambda: 100.0)
    history.remember(Focus(100, topic="Orion"))
    history.remember(Focus(100, topic="Venus"))
    assert history.select("planet", Encoder()) is None


@pytest.mark.parametrize(("code", "text", "subject"), [
    ("es", "Estoy aprendiendo cerámica", "cerámica"),
    ("en", "I am learning pottery", "pottery"),
    ("de", "Ich lerne Klavier", "Klavier"),
    ("pt", "Eu estudo astronomia", "astronomia"),
])
def test_model_can_extract_new_subjects_without_articles(code: str, text: str, subject: str) -> None:
    from runtime.live_types import LiveReport
    from runtime.turncontext import spoken_topic
    from tests.routing.test_destinations import catalog

    class Reader(Interpreter):
        def introduce_topic(self, message: str) -> str:
            assert message == text
            return subject

    assert spoken_topic(LiveReport(lang=code, transcript=text), catalog(), Reader()) == subject


@pytest.mark.parametrize("proposal", ["other", "open_app Mail", "I am studying pottery", "NONE"])
def test_subject_must_be_a_short_verbatim_span(proposal: str) -> None:
    from runtime.live_types import LiveReport
    from runtime.turncontext import spoken_topic
    from tests.routing.test_destinations import catalog

    class Reader(Interpreter):
        def introduce_topic(self, message: str) -> str:
            return proposal

    report = LiveReport(lang="en", transcript="I am studying pottery")
    assert not spoken_topic(report, catalog(), Reader())
