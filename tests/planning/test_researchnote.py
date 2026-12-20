import pytest

from runtime.actions import Action
from runtime.researchnote import ResearchNote, matches_request
from runtime.snapshot import Element, Snapshot

NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 1}
BROWSER = {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 2}
BODY = "Cats sleep 16 hours.\\nThey purr loudly in warm sunny places."
PREPARED = "Cats sleep 16 hours.\nThey purr loudly in warm sunny places."
SOURCE = ["Cats sleep 16 hours.", "They purr loudly in warm sunny places."]


def notes_snapshot(value: str = "", **changes) -> Snapshot:
    element = Element(1, "AXTextArea", "textarea", "", focused=True, value=value, **changes)
    return Snapshot(app=dict(NOTES), elements=[element])


def browser_snapshot() -> Snapshot:
    element = Element(1, "AXTextArea", "textarea", "", focused=True)
    return Snapshot(app=dict(BROWSER), elements=[element])


def ready_note(code: str = "en", request_text: str = "") -> ResearchNote:
    note = ResearchNote(code, request_text) if request_text else ResearchNote(code)
    note.read(SOURCE)
    return note


@pytest.mark.parametrize(("text", "code"), [
    ("Search the web for the best tacos and put the results in Notes.", "en"),
    ("Look up the weather in Buenos Aires and write it in my Notes.", "en"),
    ("Research the history of tango and save it to Apple Notes.", "en"),
    ("Write in Notes a summary of the web search on solar panels.", "en"),
    ("In Notes, write what you find by searching the web for cheap flights.", "en"),
    ("Busca en internet las mejores pizzas y escríbelo en Notas.", "es"),
    ("Investigá la historia del tango y guardá lo que encuentres en Notas.", "es"),
    ("Buscá en la web recetas sin gluten y anotalas en estas notas.", "es"),
    ("Busquemos cómo enseñar a un nene a andar en bici y escribamos el resumen en estas notas.", "es"),
    ("Buscar información sobre el clima y escribir el resumen en Apple Notes.", "es"),
    ("En estas notas escribí lo que encuentres buscando en la web sobre energía solar.", "es"),
    ("Chequeá en internet los precios y agregalos a Notas.", "es"),
    ("Buscalo en internet y anotalo en Notas.", "es"),
])
def test_research_then_save_to_notes_is_recognized_in_both_orders(text: str, code: str) -> None:
    assert matches_request(text, code)


@pytest.mark.parametrize(("text", "code"), [
    ("Search my notes for the recipe.", "en"),
    ("Search in my notes for tacos and write it in Notes.", "en"),
    ("Find my notes about the meeting.", "en"),
    ("What should I write in Notes about web search?", "en"),
    ("How do I search the web and save to Notes?", "en"),
    ("What's the best way to search the web and save to Notes?", "en"),
    ("Don't search the web or write in Notes.", "en"),
    ("Search the web without saving to Notes.", "en"),
    ("Read my notes and search the web.", "en"),
    ("Write a note about web search.", "en"),
    ("Search the web for how to write in Notes.", "en"),
    ("Buscá en mis notas las recetas y escribí en Notas.", "es"),
    ("Qué debería escribir en Notas después de buscar en la web?", "es"),
    ("Cómo hago para buscar en la web y guardar en Notas?", "es"),
    ("No busques en internet ni escribas en Notas.", "es"),
    ("Buscá en la web sin guardar en Notas.", "es"),
    ("Leé mis notas y buscá en la web.", "es"),
    ("Mostrame las notas después de buscar en internet.", "es"),
    ("Buscá en internet cómo escribir en Notas.", "es"),
])
def test_notes_searches_inspection_advice_and_negation_are_not_requests(text: str, code: str) -> None:
    assert not matches_request(text, code)


def test_empty_text_and_unknown_language_never_match() -> None:
    assert not matches_request("", "en")
    assert not matches_request("   ", "es")
    assert not matches_request("Search the web and save to Notes", "fr")


def test_hint_requires_a_source_read_one_type_action_and_literal_newlines() -> None:
    hint = ResearchNote("en").hint(browser_snapshot())

    assert "read" in hint and "editor" in hint and "one type action" in hint
    assert "\\n" in hint and "new note" in hint


def test_hint_names_the_current_note_once_the_source_is_read_in_notes() -> None:
    hint = ready_note().hint(notes_snapshot("Old note"))

    assert "AXTextArea" in hint and "one type action" in hint and "\\n" in hint
    assert "new note" in hint


def test_source_read_ignores_blank_rows_and_does_not_keep_a_title() -> None:
    note = ResearchNote("en")
    note.read(["   ", ""])

    assert note.retry(Action("open_app", text="Notes"), browser_snapshot())
    assert note.retry(Action("done"), browser_snapshot())

    note.read(["Cats sleep 16 hours."])

    assert note.retry(Action("open_app", text="Notes"), browser_snapshot()) == ""
    assert "Cats sleep 16 hours." not in note.failure()


@pytest.mark.parametrize("snapshot", [
    Snapshot(app=dict(BROWSER), elements=[Element(1, "AXTextArea", "textarea", "", focused=True)]),
    Snapshot(app=dict(NOTES), elements=[Element(1, "AXTextArea", "textarea", "", focused=False)]),
    Snapshot(app=dict(NOTES), elements=[Element(1, "AXTextField", "textfield", "", focused=True)]),
    Snapshot(app=dict(NOTES), elements=[Element(1, "AXTextArea", "textarea", "", focused=True, secure=True)]),
    Snapshot(app=dict(NOTES), elements=[Element(1, "AXTextArea", "textarea", "", focused=True, seen=True)]),
])
def test_typing_requires_the_focused_safe_notes_editor(snapshot: Snapshot) -> None:
    assert ready_note().retry(Action("type", text=BODY), snapshot)


def test_wrong_target_field_is_rejected_even_when_another_editor_is_focused() -> None:
    snapshot = Snapshot(app=dict(NOTES), elements=[
        Element(1, "AXTextField", "textfield", "", focused=True),
        Element(2, "AXTextArea", "textarea", "", focused=True),
    ])

    assert ready_note().retry(Action("type", target=1, text=BODY), snapshot)
    assert ready_note().retry(Action("type", target=2, text=BODY), snapshot) == ""


@pytest.mark.parametrize("body", [
    "Short title",
    "one two three four five six",
    "internationalization localization metadata configuration",
])
def test_title_only_body_is_rejected(body: str) -> None:
    assert ready_note().retry(Action("type", text=body), notes_snapshot())


def test_body_needs_a_real_source_read_before_typing() -> None:
    note = ResearchNote("en")

    assert note.retry(Action("type", text=BODY), notes_snapshot())
    note.read(["Cats sleep 16 hours."])
    note.read(["They purr loudly in warm sunny places."])

    assert note.retry(Action("type", text=BODY), notes_snapshot()) == ""


def test_body_numbers_must_appear_in_the_source() -> None:
    assert ready_note().retry(Action("type", text=BODY.replace("16", "99")), notes_snapshot())
    assert ready_note().retry(Action("type", text=BODY), notes_snapshot()) == ""


def test_premature_done_and_answer_are_retried_correctly() -> None:
    note = ready_note()
    snapshot = notes_snapshot("Old note")

    assert note.retry(Action("done"), snapshot)
    assert note.retry(Action("answer", text="Done"), snapshot)
    assert note.retry(Action("confirm", text="Save?"), snapshot)


def test_notes_keys_only_allow_end_or_a_requested_new_note_after_reading() -> None:
    snapshot = notes_snapshot("Old note")

    assert ready_note().retry(Action("key", text="cmd+a"), snapshot)
    assert ready_note().retry(Action("key", text="cmd+n"), snapshot)
    assert ready_note("en", "search the web and create a new note").retry(Action("key", text="cmd+n"), snapshot) == ""
    assert ready_note().retry(Action("key", text="end"), snapshot) == ""
    assert ready_note().retry(Action("key", text="cmd+l"), browser_snapshot())


def test_prepare_converts_literal_newlines_only_for_a_valid_notes_body() -> None:
    action = Action("type", text=BODY)

    assert ready_note().prepare(action, notes_snapshot()).text == PREPARED
    assert ready_note().prepare(action, browser_snapshot()).text == BODY
    assert ready_note().prepare(Action("type", text="Short title"), notes_snapshot()).text == "Short title"
    assert ResearchNote("en").prepare(action, notes_snapshot()).text == BODY


def test_prepare_appends_a_newline_before_the_body_when_the_current_note_needs_it() -> None:
    action = Action("type", text=BODY)

    assert ready_note().prepare(action, notes_snapshot("Old note")).text == "\n" + PREPARED
    assert ready_note().prepare(action, notes_snapshot("Old note\n")).text == PREPARED
    assert ready_note().prepare(Action("type", text="\\n" + BODY), notes_snapshot("Old note")).text == "\n" + PREPARED


def test_failure_is_localized_and_actionable() -> None:
    english = ResearchNote("en").failure()
    spanish = ResearchNote("es").failure()

    assert "editor" in english and "try again" in english
    assert "editor" in spanish and "intente" in spanish


def test_unknown_research_note_language_fails_closed() -> None:
    with pytest.raises(KeyError):
        ResearchNote("fr")


@pytest.mark.parametrize(("code", "request_text"), [("es", "Escribí una nota nueva"), ("en", "Write a new note")])
def test_new_note_cannot_write_into_the_old_document(code: str, request_text: str) -> None:
    note = ready_note(code, request_text)
    create = Action("key", text="cmd+n")
    write = Action("type", text=BODY)

    assert note.retry(write, notes_snapshot())
    assert not note.retry(create, notes_snapshot("Existing"))
    note.applied(create)
    assert note.retry(create, notes_snapshot())
    assert note.retry(write, notes_snapshot("Existing"))
    assert not note.retry(write, notes_snapshot())


@pytest.mark.parametrize("action", [Action("key", text="cmd+q"), Action("open_app", text="Terminal"),
                                    Action("paste"), Action("press", target=1)])
def test_a_web_source_cannot_redirect_a_research_task(action: Action) -> None:
    assert ready_note().retry(action, browser_snapshot())


@pytest.mark.parametrize(("code", "request_text"), [
    ("en", "Search the web and write a note in Scratch Pad"),
    ("es", "Buscá en internet y escribí una nota en Scratch Pad"),
])
def test_the_spoken_destination_selects_a_native_editor(code: str, request_text: str) -> None:
    assert matches_request(request_text, code)
    note = ready_note(code, request_text)
    assert note.retry(Action("open_app", text="Scratch Pad"), browser_snapshot()) == ""
    assert note.retry(Action("open_app", text="Notes"), browser_snapshot())
    editor = notes_snapshot()
    editor.app.update(name="Scratch Pad", bundle_id="example.editor")
    assert not note.retry(Action("type", 1, text=BODY), editor)
    assert note.retry(Action("type", 1, text=BODY), notes_snapshot())
