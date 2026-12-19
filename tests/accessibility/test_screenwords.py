from __future__ import annotations

from runtime.axtree import Element, Snapshot
from runtime.screenwords import ScreenWordLimits, configured_limits, limits_from, screen_words

LIMITS = ScreenWordLimits(kinds=frozenset({"button", "row", "link"}), max_labels=3, min_characters=3,
                          max_characters=20)


def element(label: str, kind: str = "button", **fields) -> Element:
    return Element(id=1, role="AXButton", kind=kind, label=label, **fields)


def snapshot(*elements: Element) -> Snapshot:
    return Snapshot(app={"name": "Notes"}, elements=list(elements))


def test_the_labels_of_visible_controls_are_taken_in_screen_order():
    assert screen_words(snapshot(element("Nueva nota"), element("Bariloche", "row")), LIMITS) == [
        "Nueva nota", "Bariloche"]


def test_no_snapshot_gives_no_words():
    assert screen_words(None, LIMITS) == []


def test_kinds_outside_the_list_are_left_out():
    assert screen_words(snapshot(element("Archivo > Guardar", "menu"), element("Buscar", "textfield")), LIMITS) == []


def test_secret_hidden_and_pixel_read_elements_are_left_out():
    hidden = [element("Contraseña", secure=True), element("Abajo del todo", offscreen=True),
              element("Leído", seen=True)]

    assert screen_words(snapshot(*hidden), LIMITS) == []


def test_a_link_to_another_site_is_left_out():
    assert screen_words(snapshot(element("Compartir", "link", leaves="ads.example")), LIMITS) == []


def test_labels_too_short_too_long_or_without_letters_are_left_out():
    labels = [element("OK"), element("Un título de artículo demasiado largo"), element("12:30")]

    assert screen_words(snapshot(*labels), LIMITS) == []


def test_a_label_is_taken_once_whatever_its_case_and_spacing():
    assert screen_words(snapshot(element("Enviar"), element(" enviar "), element("ENVIAR")), LIMITS) == ["Enviar"]


def test_no_more_than_the_maximum_number_of_labels_is_taken():
    names = ["Ana", "Beto", "Carla", "Dario"]

    assert screen_words(snapshot(*[element(name) for name in names]), LIMITS) == ["Ana", "Beto", "Carla"]


def test_a_missing_section_takes_no_label():
    assert screen_words(snapshot(element("Enviar")), limits_from({})) == []


def test_the_product_reads_kinds_and_bounds_from_the_speech_settings():
    limits = configured_limits()

    assert "button" in limits.kinds and "menu" not in limits.kinds
    assert 0 < limits.min_characters < limits.max_characters
    assert limits.max_labels > 0
