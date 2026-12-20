import pytest

from runtime.fast import Router
from runtime.lang import available, document
from transcription.langid import detect


def _router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None,
                  is_folder=lambda path: False)


@pytest.mark.parametrize("command", ["Compare two tracks", "Please compare the layers", "Compare both branches"])
def test_an_explicit_task_marker_outranks_a_near_verb_in_another_language(command: str) -> None:
    router = _router()

    assert router.language(command, "en") == "en"
    assert router.task_like(command, "en")
    assert router.is_task(router.parse(command, "en", final=True), command, "en")


@pytest.mark.parametrize(("language", "text", "expected"), [
    ("en", "Abrí el navegador", "es"),
    ("es", "Open the browser", "en"),
])
def test_a_missing_task_marker_still_allows_normal_fallback(language: str, text: str, expected: str) -> None:
    assert _router().language(text, language) == expected


@pytest.mark.parametrize(("language", "command"), [
    ("en", "Review the edits in the draft"),
    ("en", "Cross-check both sources"),
    ("en", "Analyze the current arrangement"),
    ("es", "Cotejá las dos versiones"),
    ("es", "Analizar ambas pistas"),
    ("fr", "Compare les deux versions"),
    ("de", "Vergleiche die Entwürfe"),
    ("uk", "Порівняй обидва варіанти"),
])
def test_reasoning_requests_are_tasks_even_without_a_known_action_verb(language: str, command: str) -> None:
    router = _router()
    steps = router.parse(command, language, final=True)

    assert router.is_task(steps, command, language)
    assert router.understood(command, language)


@pytest.mark.parametrize("command", ["Type 'review the plan'", "Search for code review", "Press Review"])
def test_a_subject_or_a_button_name_does_not_start_a_review(command: str) -> None:
    router = _router()
    assert not router.is_task(router.parse(command, "en", final=True), command, "en")


def test_registered_task_openings_never_dispatch_a_direct_action() -> None:
    router = _router()
    for language in available():
        for phrase in router.pack(language).task_openings:
            command = " ".join((*phrase, "Atlas", "Nova"))
            steps = router.parse(command, language, final=True)

            assert steps and all(step.line is None for step in steps), (language, command)
            assert router.is_task(steps, command, language), (language, command)


def test_automatic_language_preserves_a_complete_task_opening() -> None:
    router = _router()
    for language in available():
        for phrase in router.pack(language).task_openings:
            command = " ".join((*phrase, "Atlas", "Nova"))
            selected = detect(command, default="en")
            steps = router.parse(command, selected, final=True)

            assert router.is_task(steps, command, selected), (language, command, selected)
            assert all(step.line is None for step in steps), (language, command, selected)


@pytest.mark.parametrize(("language", "command"), [
    ("en", "Go over the details"),
    ("en", "Take a look at both diagrams"),
    ("cs", "Rozeber podklady"),
    ("da", "Tjek resultatet"),
    ("el", "Έλεγξε τα στοιχεία"),
    ("fi", "Käy läpi molemmat versiot"),
    ("fr", "Relis la description"),
    ("it", "Dai un'occhiata al progetto"),
    ("lt", "Peržvelk pakeitimus"),
    ("pl", "Sprawdź raport"),
    ("pt", "Analisa a fotografia"),
    ("ru", "Сверь расчёты"),
    ("sk", "Rozober výsledky"),
])
def test_alternate_review_phrases_keep_the_whole_request(language: str, command: str) -> None:
    router = _router()
    selected = detect(command, default="en")
    steps = router.parse(command, selected, final=True)

    assert selected == language
    assert router.is_task(steps, command, selected)
    assert all(step.line is None for step in steps)


def test_visible_conditions_keep_their_language_before_a_second_transcription() -> None:
    router = _router()
    for language in available():
        terms = document(language).get("visible_goals", {})
        for phrase in terms.get("list_end", ()):
            command = f"Atlas {phrase}"
            assert detect(command, default="en") == language, command
            assert router.understood(command, language), command
            steps = router.parse(command, language, final=True)
            assert len(steps) == 1 and steps[0].intent == "goal"


def test_visible_condition_respects_candidates_and_dangerous_negation() -> None:
    phrase = "bis der Zähler 17 erreicht"
    assert detect("Atlas " + phrase, ["en", "es"], default="en") != "de"
    assert detect("Do not delete anything " + phrase, default="de") == "en"
    assert detect('Type "Atlas ' + phrase + '"', default="de") == "en"
