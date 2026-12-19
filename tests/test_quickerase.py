from datetime import datetime
from pathlib import Path

import pytest
import yaml

from runtime import lang, marks

FIXED = datetime(2026, 12, 19, 9, 30)
OVERLAY_WORDS = {
    "annotation", "annotations", "drawing", "drawings", "mark", "marks", "note", "notes",
    "overlay", "scribble", "scribbles", "stroke", "strokes",
    "anotacion", "anotaciones", "dibujo", "dibujos", "garabato", "garabatos",
    "marca", "marcas", "nota", "notas", "trazo", "trazos",
}
SCREEN_WORDS = {"screen", "pantalla"}
DELETION_WORDS = {"delete", "remove", "eliminar", "elimina", "eliminá", "elimine"}


def quick_erases() -> list[tuple[str, str]]:
    path = Path(__file__).resolve().parents[1] / "data" / "eval" / "challenges" / "quick.yaml"
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases: list[tuple[str, str]] = []
    for entry in entries.values():
        if entry.get("kind") != "erase":
            continue
        for code in ("es", "en"):
            cases.append((code, str(entry[code][0])))
    return cases


@pytest.mark.parametrize("code, said", quick_erases())
def test_every_quick_erase_phrase_asks_for_every_mark_to_go_away(code: str, said: str) -> None:
    line = marks.reply_line(said, code, FIXED)

    assert line == "erase"


@pytest.mark.parametrize("code, said", [
    ("en", "Erase the annotations"),
    ("en", "Clear the annotations on the screen"),
    ("en", "Clear the drawings from the screen"),
    ("en", "Clear the screen annotations"),
    ("en", "Erase the marks on the screen"),
    ("en", "Wipe the marks off the screen"),
    ("en", "Clear the overlay annotations"),
    ("en", "Erase the marks drawn on the screen"),
    ("es", "Borrá las anotaciones"),
    ("es", "Borra las anotaciones de la pantalla"),
    ("es", "Borrá los dibujos de la pantalla"),
    ("es", "Limpiá la pantalla de anotaciones"),
    ("es", "Limpiá las marcas de la pantalla"),
    ("es", "Limpiá todos los trazos de la pantalla"),
    ("es", "Borrá las marcas dibujadas en la pantalla"),
    ("es", "Borrar las anotaciones de la pantalla"),
    ("es", "Limpie la pantalla de anotaciones"),
])
def test_common_definite_erase_forms_ask_for_every_mark_to_go_away(code: str, said: str) -> None:
    line = marks.reply_line(said, code, FIXED)

    assert line == "erase"


@pytest.mark.parametrize("code, said", [
    ("en", "Could you clear the screen annotations?"),
    ("en", "Could you please clear the annotations on the screen?"),
    ("en", "Can you erase the marks on the screen?"),
    ("en", "Would you kindly clear the annotations from the screen?"),
    ("en", "Would you please erase the annotations?"),
    ("en", "I need you to erase the marks on the screen"),
    ("en", "Please erase all the annotations on the screen"),
    ("en", "Hey, erase the marks drawn on the screen"),
    ("en", "Could you remove the scribbles from the screen?"),
    ("es", "¿Podés limpiar las anotaciones de la pantalla?"),
    ("es", "¿Podrías eliminar los garabatos de la pantalla?"),
    ("es", "Necesito que borres las marcas de la pantalla"),
    ("es", "¿Serías tan amable de limpiar las anotaciones de la pantalla?"),
    ("es", "Por favor, borrá todas las anotaciones de la pantalla"),
    ("es", "Che, borrá las marcas dibujadas en la pantalla"),
    ("es", "Me podrías limpiar la pantalla"),
    ("es", "¿Me harías el favor de limpiar la pantalla?"),
])
def test_polite_erase_requests_ask_for_every_mark_to_go_away(code: str, said: str) -> None:
    line = marks.reply_line(said, code, FIXED)

    assert line == "erase"


@pytest.mark.parametrize("code, said", [
    ("en", "erase"),
    ("en", "clear"),
    ("en", "wipe"),
    ("en", "clear it"),
    ("en", "clear all"),
    ("en", "erase all"),
    ("en", "erase everything"),
    ("en", "clear everything"),
    ("es", "borrá"),
    ("es", "borra"),
    ("es", "limpiá"),
    ("es", "limpia"),
    ("es", "borrá todo"),
    ("es", "limpiá todo"),
    ("es", "limpiá la pantalla de la compu"),
])
def test_generic_or_ambiguous_erase_requests_are_not_matched(code: str, said: str) -> None:
    line = marks.reply_line(said, code, FIXED)

    assert line is None


@pytest.mark.parametrize("code, said", [
    ("en", "clear the notes"),
    ("en", "erase the notes"),
    ("en", "erase the file"),
    ("en", "erase the files"),
    ("en", "clear the trash"),
    ("en", "clear the history"),
    ("en", "clear the table"),
    ("en", "erase the annotations in the document"),
    ("es", "borrá las notas de la reunión"),
    ("es", "borrá los archivos"),
    ("es", "borrá la carpeta"),
    ("es", "borrá el documento"),
    ("es", "borrá los mensajes"),
    ("es", "borrá la cuenta"),
    ("es", "limpiá el escritorio"),
    ("es", "limpiá los archivos"),
    ("es", "borrá las anotaciones del documento"),
])
def test_erase_words_do_not_match_other_nouns(code: str, said: str) -> None:
    line = marks.reply_line(said, code, FIXED)

    assert line is None


@pytest.mark.parametrize("code, said", [
    ("en", "delete the drawings"),
    ("en", "delete the annotations"),
    ("en", "delete the marks"),
    ("en", "delete the files"),
    ("en", "remove the annotations"),
    ("en", "remove the drawings"),
    ("en", "remove the marks"),
    ("en", "remove the files"),
    ("es", "eliminá los dibujos"),
    ("es", "eliminá las anotaciones"),
    ("es", "eliminá las marcas"),
    ("es", "eliminá los garabatos"),
    ("es", "borrá los archivos"),
    ("es", "borrá las anotaciones del documento"),
])
def test_deletion_requests_are_not_mistaken_for_erasing_marks(code: str, said: str) -> None:
    line = marks.reply_line(said, code, FIXED)

    assert line is None


def test_every_erase_word_names_the_overlay_or_the_screen() -> None:
    for code in ("es", "en"):
        for phrase in lang.load(code).fast["erase_words"]:
            tokens = marks.folded_words(str(phrase))

            assert len(tokens) >= 2, phrase
            assert set(tokens) & (OVERLAY_WORDS | SCREEN_WORDS), phrase


def test_deletion_words_in_erase_words_always_name_the_screen_overlay() -> None:
    for code in ("es", "en"):
        for phrase in lang.load(code).fast["erase_words"]:
            tokens = marks.folded_words(str(phrase))

            if not set(tokens) & DELETION_WORDS:
                continue

            assert set(tokens) & OVERLAY_WORDS, phrase
            assert set(tokens) & SCREEN_WORDS, phrase
