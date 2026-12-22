from __future__ import annotations

import pytest

from runtime.axtree import Element, Snapshot
from runtime.planner import user_message
from runtime.relevance.tokens import command_words, is_named, label_score, word_overlap

TARGET_ID = 501
BOILERPLATE_COUNT = 250


def _screen(message: str) -> str:
    return message.split("<screen_data>\n", 1)[1].split("\n</screen_data>", 1)[0]


def _bilingual_screen() -> Snapshot:
    elements: list[Element] = []
    for index in range(1, BOILERPLATE_COUNT + 1):
        elements.append(Element(index * 2 - 1, "AXButton", "button", f"The quick item {index}"))
        elements.append(Element(index * 2, "AXButton", "button", f"La opción de menú {index}"))
    return Snapshot(app={"name": "Docs"}, window="Board", elements=elements)


@pytest.mark.parametrize(("language", "command", "label"), [
    ("en", "download the invoice", "Invoice"),
    ("es", "descargá la factura", "Descargar factura"),
])
def test_meaningful_offscreen_request_beats_boilerplate_on_large_bilingual_screen(
        language: str, command: str, label: str) -> None:
    snapshot = _bilingual_screen()
    snapshot.elements.append(Element(TARGET_ID, "AXButton", "button", label, offscreen=True))

    screen = _screen(user_message(language, command, snapshot, [], values=True))

    assert f'#{TARGET_ID} button "{label}"' in screen


def test_command_words_drop_fillers_and_articles_when_specific_terms_remain() -> None:
    assert command_words("download the invoice") == ("download", "invoice")
    assert command_words("descargá la factura de la cuenta") == ("descarga", "factura", "cuenta")
    assert command_words("por favor abrí el menú") == ("abri", "menu")


def test_command_words_keep_stop_words_when_no_specific_term_remains() -> None:
    assert command_words("de la") == ("de", "la")
    assert command_words("the") == ("the",)


def test_command_words_preserve_short_acronyms() -> None:
    assert command_words("open AI") == ("open", "ai")
    assert command_words("press OK") == ("press", "ok")
    assert command_words("abrí la UI") == ("abri", "ui")


def test_short_acronyms_match_only_exactly() -> None:
    assert word_overlap("ai", "ai") == 1.0
    assert word_overlap("ai", "air") == 0.0
    assert word_overlap("ui", "uikit") == 0.0


def test_a_later_turn_on_the_same_screen_scores_no_label_again() -> None:
    snapshot = _bilingual_screen()
    first = user_message("en", "download the invoice", snapshot, [], values=True)
    scored = label_score.cache_info().misses

    later = user_message("en", "download the invoice", snapshot, [], values=True)

    assert later == first
    assert label_score.cache_info().misses == scored


@pytest.mark.parametrize(("command", "name"), [
    ("export the document to pdf", "Export as PDF…"),
    ("exportá esto a pdf", "Exportar como PDF…"),
    ("mostrame la barra de favoritos", "Mostrar barra de favoritos"),
    ("duplicá esta pestaña", "Duplicar"),
])
def test_a_command_names_an_item_by_its_words(command: str, name: str) -> None:
    assert is_named(name, command_words(command))


@pytest.mark.parametrize(("command", "name"), [
    ("open the bank", "Bank account overdue"),
    ("open my bank account", "Bank account overdue"),
    ("open the bank", "Open Loan"),
    ("comment this", "Command"),
    ("", "Duplicate"),
    ("duplicate", ""),
])
def test_a_command_that_says_part_of_a_name_does_not_name_it(command: str, name: str) -> None:
    assert not is_named(name, command_words(command))
