import pytest

from runtime import lang
from runtime.progress.goals import Outcome, parse_goal
from runtime.snapshot import Element, Snapshot

LANGUAGES = [code for code in lang.available() if lang.document(code).get("visible_goals")]


@pytest.mark.parametrize("language", LANGUAGES)
def test_counter_requires_an_exact_reading_in_a_counter_label(language: str) -> None:
    terms = lang.document(language)["visible_goals"]
    label = terms["label"][0]
    for ending in terms["counter"]:
        command = "Alpha " + ending.format(number=37)
        goal = parse_goal(command, language)

        assert goal and goal.target == "37"
        assert goal.inspect(Snapshot({}, texts=["Beta: 37"])) == Outcome.UNKNOWN
        assert goal.inspect(Snapshot({}, texts=[f"{label}: 137"])) == Outcome.PENDING
        assert goal.inspect(Snapshot({}, texts=[f"{label}: 37"])) == Outcome.REACHED
        assert parse_goal(command + " Beta", language) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_text_requires_a_visible_whole_word(language: str) -> None:
    terms = lang.document(language)["visible_goals"]
    for ending in terms["text"]:
        phrase = ending.format(text="Gamma")
        goal = parse_goal("Alpha " + phrase, language)

        assert goal and goal.target == "gamma"
        assert parse_goal(phrase, language) is None
        assert goal.inspect(Snapshot({}, texts=["GammaX"])) == Outcome.PENDING
        assert goal.inspect(Snapshot({}, texts=["Delta Gamma"])) == Outcome.REACHED


@pytest.mark.parametrize("language", LANGUAGES)
def test_row_goal_cannot_be_met_by_a_heading_or_a_hidden_row(language: str) -> None:
    terms = lang.document(language)["visible_goals"]
    for ending in terms["list_row"]:
        goal = parse_goal("Alpha " + ending.format(text="Beta"), language)
        assert goal and goal.traverses_list and goal.target == "beta"
        row = Element(1, "AXRow", "row", "Beta", offscreen=True)
        assert goal.inspect(Snapshot({}, texts=["Beta"], elements=[row])) != Outcome.REACHED
        row.offscreen = False
        assert goal.inspect(Snapshot({}, elements=[row])) == Outcome.REACHED


@pytest.mark.parametrize("language", LANGUAGES)
def test_end_of_list_needs_observed_traversal(language: str) -> None:
    for ending in lang.document(language)["visible_goals"]["list_end"]:
        goal = parse_goal("Alpha " + ending, language)

        assert goal and goal.ends_at_list_end
        assert goal.inspect(Snapshot({}, texts=["Beta"])) != Outcome.REACHED


@pytest.mark.parametrize("language", [*LANGUAGES, "en", "es"])
def test_quoted_goal_is_payload_but_the_target_may_be_quoted(language: str) -> None:
    phrases = {"en": "until you see {text}", "es": "hasta que veas {text}"}
    if language in LANGUAGES:
        phrases[language] = lang.document(language)["visible_goals"]["text"][0]

    phrase = phrases[language]
    assert parse_goal('Alpha "Beta ' + phrase.format(text="Gamma") + '"', language) is None
    goal = parse_goal("Alpha " + phrase.format(text='"Gamma"'), language)
    assert goal and goal.target == "gamma"


@pytest.mark.parametrize(("language", "command"), [
    ("en", "Scroll until Gamma appears in the table"),
    ("es", "Bajá hasta que aparezca Gamma en la lista"),
    ("es", "Avanzar hasta que se vea Gamma en los resultados"),
])
def test_a_target_appearing_in_a_collection_must_be_a_row(language: str, command: str) -> None:
    goal = parse_goal(command, language)
    assert goal and goal.traverses_list and goal.target == "gamma"
    assert goal.inspect(Snapshot({}, texts=["Gamma"])) != Outcome.REACHED
