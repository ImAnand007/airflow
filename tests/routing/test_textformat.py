from __future__ import annotations

import pytest

from runtime.actions import parse_line
from runtime.fast import BRAIN, Step
from runtime.live import LiveCommand
from runtime.quantity import is_beyond_a_press
from runtime.session_types import Report
from runtime.textformat import changes_words, formats_nothing, missed_its_text, names_its_text, names_one_word
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession

PRESSED = 'press checkbox "Bold (⌘B)"'


@pytest.mark.parametrize(("code", "text", "is_named"), [
    ("es", "poné en negrita el título", True), ("es", "poné el título en negrita", True),
    ("es", "poner en cursiva el primer párrafo", True), ("es", "subrayá la palabra Mendoza", True),
    ("es", "sacale la negrita al título", True), ("es", "poné todo en negrita", True),
    ("en", "make the title bold", True), ("en", "underline the first paragraph", True),
    ("es", "poné negrita", False), ("es", "activá la negrita", False), ("es", "ponelo en negrita", False),
    ("es", "poné esto en negrita", False), ("es", "apretá el botón negrita", False), ("es", "subrayalo", False),
    ("es", "poné en negrita lo que está seleccionado", False), ("es", "poné el título más arriba", False),
    ("en", "turn on bold", False), ("en", "turn bold off", False), ("en", "bold", False), ("en", "make it bold", False),
    ("es", "podés poner negrita", False), ("es", "podés ponerlo en negrita", False),
    ("es", "me ponés esto en negrita", False), ("es", "volvé a poner negrita", False),
    ("en", "can you make it bold", False), ("en", "could you make this bold", False),
    ("es", "me podés poner el título en negrita", True), ("es", "quiero el título en negrita", True),
    ("en", "could you make the title bold", True), ("en", "i want the title in bold", True),
    ("en", "bold the selection", False), ("en", "open the title", False), ("fr", "mets le titre en gras", False), ("en", "", False)])
def test_a_format_said_with_the_text_it_is_for_is_more_than_one_press(code: str, text: str, is_named: bool) -> None:
    assert names_its_text(text, code) is is_named
    assert is_beyond_a_press(text, code, None) is is_named


@pytest.mark.parametrize(("code", "text", "is_one_word"), [
    ("es", "poné en negrita la palabra Mendoza", True), ("en", "make the word Friday italic", True),
    ("es", "poné en negrita el título", False), ("en", "delete the word Friday", False)])
def test_a_format_may_be_for_one_word(code: str, text: str, is_one_word: bool) -> None:
    assert names_one_word(text, code) is is_one_word


@pytest.mark.parametrize(("code", "text", "is_changed"), [
    ("es", "poné en negrita la palabra Mendoza", True), ("es", "¿podés eliminar el último párrafo?", True),
    ("es", "borrá la frase Cada uno paga su parte", True), ("es", "cambiar viernes por sábado", True),
    ("es", "borrá el cuadro que dice Lima", False), ("es", "borrá esto", False), ("es", "borralo", False),
    ("es", "agregá un párrafo que diga Lima", False), ("es", "poné negrita", False), ("es", "borrá todo", False),
    ("es", "borrá la frase Cada uno paga su parte.", True), ("es", "poné todo en negrita", False), ("es", "borrá todas las comas", False),
    ("es", "cambiá el nombre por Lima", False), ("en", "make all the text bold", False), ("en", "delete every comma", False),
    ("en", "delete the word Friday", True), ("en", "turn the first line into a heading", True), ("en", "replace Friday with Monday", True),
    ("en", "delete this image", False), ("en", "delete that", False), ("en", "turn on bold", False), ("en", "", False),
    ("fr", "efface le mot Lima", False)])
def test_a_request_may_change_words_that_are_already_written(code: str, text: str, is_changed: bool) -> None:
    assert changes_words(text, code) is is_changed


@pytest.mark.parametrize(("lines", "is_empty"), [
    ([PRESSED], True), (["key cmd+b"], True), (['open_app "Notes"', "focus #3", 'press menu "Format > Bold"'], True),
    (['press checkbox "Negrita"'], True), ([], False), (['press button "Share"'], False),
    (['select_text "Lima"', PRESSED], False), (["select all", "key cmd+b"], False), (["drag #9 1 2 30 2", PRESSED], False),
    (["press #9 40 20", "key cmd+shift+right", PRESSED], False), (["open #9 40 20", PRESSED], False),
    (["key cmd+a", PRESSED], False), ([PRESSED, 'type "Lima"'], False), (['press row "Lima"', PRESSED], False)])
def test_a_format_acts_on_nothing_when_no_step_selected_or_wrote_a_text(lines: list[str], is_empty: bool) -> None:
    assert formats_nothing(map(parse_line, lines)) is is_empty


@pytest.mark.parametrize(("transcript", "status", "is_missed"), [
    ("make the title bold", "done", True), ("turn on bold", "done", False), ("make the title bold", "failed", False)])
def test_a_task_misses_its_text_when_it_named_one_and_the_format_ran_alone(transcript: str, status: str, is_missed: bool) -> None:
    report = Report(lang="en", transcript=transcript)
    report.actions = [{"line": "press #4", "status": status, "kind": "checkbox", "label": "Bold (⌘B)"}]

    assert missed_its_text(report) is is_missed


@pytest.mark.parametrize(("request_text", "planned", "chosen"), [("poné en negrita el título", 1, 0), ("poné negrita", 0, 1)])
def test_the_planner_and_not_the_selector_formats_a_text_that_was_named(request: pytest.FixtureRequest, request_text: str,
                                                                        planned: int, chosen: int) -> None:
    pressed = {"line": "press #4", "status": "done", "kind": "checkbox", "label": "Negrita"}
    selector, planner = FakeSession([pressed]), FakeSession([pressed])
    live = LiveCommand(selector, FakeExecutor(), router=FakeRouter({}), log=lambda *_: None, cloud=planner)
    request.addfinalizer(live.close)

    live._brain_clause(Step(0, "other", BRAIN, None, request_text), "es")

    assert (len(planner.calls), len(selector.calls)) == (planned, chosen)
