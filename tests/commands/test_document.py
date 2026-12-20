from dataclasses import replace

import pytest

from runtime import lang
from runtime.progress.goals import direct_scroll_goal
from runtime.session import Session
from runtime.snapshot import Element, Snapshot
from tests.commands.test_locallist import ListSession, run

COMMAND = "Scroll down until you see Orion"


class Document(ListSession):
    _budget = Session._budget
    moving = True

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = super()._read_front(heard)
        step = len(self.ex.ran)
        text = f"Paragraph {step}" if self.moving else "First paragraph"
        caption = Element(1, "AXButton", "button", "Orion", value=str(step))
        return replace(snapshot, texts=["Orion" if step == self.length else text], elements=[caption])


@pytest.mark.parametrize(("code", "command"), [
    ("en", COMMAND),
    ("es", "Bajá hasta que veas Orion"),
    ("pt", "Role para baixo até aparecer Orion"),
    ("de", "Scrolle nach unten bis Orion erscheint"),
    ("ru", "Прокрути вниз, пока не увидишь Orion"),
    ("it", "Scorri finché non compare Orion"),
    ("mt", "Inżel 'l isfel sakemm tara Orion"),
])
def test_local_scroll_stops_at_visible_document_text(code: str, command: str) -> None:
    session = Document()

    report = run(session, command, code)

    assert not report.error and not report.cloud_calls and not report.brain_calls
    assert session.ex.ran == ["scroll down"] * 20


@pytest.mark.parametrize("length", [0, 1, 15, 16, 17, 100])
def test_a_text_goal_requires_no_extra_scroll_at_the_boundary(length: int) -> None:
    session = Document()
    session.length = length

    report = run(session, COMMAND)

    assert not report.error and session.ex.ran == ["scroll down"] * length


@pytest.mark.parametrize("change", ["window", "page", "dialog", "private", "missing", "stop", "revision", "app"])
def test_an_interruption_invalidates_a_text_match(change: str) -> None:
    session = Document()
    session.change = change
    session.length = 1

    assert run(session, COMMAND).error
    assert session.ex.ran == ["scroll down"]


def test_a_changing_button_cannot_keep_a_stalled_document_moving() -> None:
    session = Document()
    session.moving = False

    assert run(session, COMMAND).error
    assert session.ex.ran == ["scroll down"] * 2


@pytest.mark.parametrize(("code", "command"), [
    ("en", "scroll down until you see Orion in the list"),
    ("en", "scroll until the counter shows 42"),
    ("en", "scroll until you see Orion and press Enter"),
    ("en", "scroll until you see Orion, then move down"),
    ("en", "scroll until you see Orion; close the window"),
    ("en", "scroll until you see Orion. Open the editor"),
    ("en", "do not scroll until you see Orion"),
    ("es", "bajá hasta que veas Orion y después enviá el mensaje"),
    ("it", "non scorrere finché non compare Orion"),
    ("it", "scorri finché non compare Orion e non proseguire"),
    ("it", "scorri finché non compare elimina"),
])
def test_local_document_scroll_never_reinterprets_other_requests(code: str, command: str) -> None:
    session = Document()

    run(session, command, code)

    assert not session.ex.ran


@pytest.mark.parametrize("code", lang.available())
def test_each_language_can_find_a_phrase_in_a_document(code: str) -> None:
    pack = lang.document(code)
    action = pack["list_navigation"]["page_actions"][0]
    templates = {"en": "until you see {text}", "es": "hasta que veas {text}"}
    template = templates.get(code) or pack["visible_goals"]["text"][0]
    session = Document()

    report = run(session, action + " " + template.format(text="Orion"), code)

    assert not report.error and session.ex.ran == ["scroll down"] * 20


@pytest.mark.parametrize("separator", ["\n", "\r", "; ", ". ", " and "])
def test_a_second_instruction_is_not_part_of_the_destination(separator: str) -> None:
    text = COMMAND + separator + "open Notes"
    assert direct_scroll_goal(text, "en") is None
    assert direct_scroll_goal(text + " in the list", "en") is None


@pytest.mark.parametrize("action", ["scroll down the page", "scroll down,"])
def test_an_explicit_collection_is_never_reinterpreted_as_document_text(action: str) -> None:
    text = action + " until you see Orion in the list"
    goal = direct_scroll_goal(text, "en")
    assert goal and goal.traverses_list and goal.target == "orion"


@pytest.mark.parametrize("change", ["private", "missing", "dialog"])
def test_an_unavailable_document_never_receives_the_first_scroll(change: str) -> None:
    session = Document()
    session.change = change
    session.change_at = 0

    assert run(session, COMMAND).error
    assert not session.ex.ran


@pytest.mark.parametrize(("code", "text"), [
    ("it", "Scorri verso il basso finché non appare Orion"),
    ("pt", "Role a página para baixo até ver Orion"),
    ("uk", "Прокрути сторінку вниз, доки не побачиш Orion"),
    ("de", "Nach unten scrollen bis Orion erscheint"),
])
def test_explicit_direction_phrases_also_work_with_a_text_condition(code: str, text: str) -> None:
    session = Document()

    report = run(session, text, code)

    assert not report.error and session.ex.ran == ["scroll down"] * 20
