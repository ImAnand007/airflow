from __future__ import annotations

from runtime.axtree import Element, Snapshot
from runtime.screenwords import (ScreenWordLimits, configured_limits, is_a_name, is_ambiguous_name,
                                 limits_from, screen_words)

LIMITS = ScreenWordLimits(kinds=frozenset({"button", "row", "link"}), max_labels=4, min_characters=3,
                          max_characters=32, max_names=4, name_min_letters=4)


def element(label: str, kind: str = "button", **fields) -> Element:
    return Element(id=1, role="AXButton", kind=kind, label=label, **fields)


def window(*texts: str, title: str = "", elements: list | None = None) -> Snapshot:
    return Snapshot(app={"name": "Chrome"}, window=title, texts=list(texts), elements=list(elements or []))


# ------------------------------------------------------------------ recognition: what reads as a name
def test_a_domain_reads_as_a_name() -> None:
    assert is_a_name("chess.com", 4)
    assert is_a_name("www.chess.com", 4)


def test_a_single_capitalised_word_reads_as_a_name() -> None:
    assert is_a_name("Bariloche", 4)


def test_a_phrase_with_a_capitalised_word_after_the_first_reads_as_a_name() -> None:
    assert is_a_name("San Carlos de Bariloche", 4)


def test_a_lowercase_word_does_not_read_as_a_name() -> None:
    assert not is_a_name("vuelos", 4)


def test_a_whole_sentence_does_not_read_as_a_name() -> None:
    assert not is_a_name("Los vuelos salen a las nueve de la manana temprano", 4)


def test_a_word_shorter_than_the_minimum_does_not_read_as_a_name() -> None:
    assert not is_a_name("Ada", 4)


# ------------------------------------------------------------------ verification: when the name means one thing
def test_a_bare_site_word_the_catalogue_only_names_with_its_domain_is_ambiguous() -> None:
    assert is_ambiguous_name("chess")
    assert is_ambiguous_name("Chess.")


def test_a_domain_is_not_ambiguous() -> None:
    assert not is_ambiguous_name("chess.com")


def test_a_place_is_not_ambiguous() -> None:
    assert not is_ambiguous_name("Bariloche")


def test_a_bare_word_that_is_itself_a_site_name_is_not_ambiguous() -> None:
    assert not is_ambiguous_name("booking")


# ------------------------------------------------------------------ grounding the window's names, gains and losses
def test_the_name_a_window_shows_is_handed_to_the_speech_model() -> None:
    assert screen_words(window("Bariloche"), LIMITS) == ["Bariloche"]


def test_the_window_title_grounds_the_names_in_it() -> None:
    assert screen_words(window(title="Bariloche - Wikipedia"), LIMITS) == ["Bariloche", "Wikipedia"]


def test_a_page_line_separates_its_names() -> None:
    assert screen_words(window("Mariana Etchegaray | Presupuesto 2027"), LIMITS) == ["Mariana Etchegaray"]


def test_a_domain_on_the_page_is_grounded() -> None:
    assert screen_words(window("chess.com"), LIMITS) == ["chess.com"]


def test_a_page_word_that_could_be_the_game_is_not_grounded_as_its_site() -> None:
    assert screen_words(window("Chess", "Chess.", "Chess!", "chess.com"), LIMITS) == ["chess.com"]


def test_an_embedded_domain_does_not_ground_the_surrounding_sentence() -> None:
    snapshot = window("click here to visit chess.com", "Visita Chess.com", title="Bariloche")

    assert screen_words(snapshot, LIMITS) == ["Bariloche"]


def test_an_ordinary_sentence_on_the_page_grounds_nothing() -> None:
    assert screen_words(window("Los vuelos salen temprano y vuelven a la tarde"), LIMITS) == []


def test_a_lowercase_page_word_grounds_nothing() -> None:
    assert screen_words(window("bariloche"), LIMITS) == []


def test_the_names_of_a_synthetic_window_are_exactly_the_ones_it_shows() -> None:
    shown = ["Bariloche", "chess.com", "Mariana Etchegaray", "Chess", "vuelos",
             "Presupuesto 2027", "Informe trimestral"]

    assert screen_words(window(*shown), LIMITS) == ["Bariloche", "chess.com", "Mariana Etchegaray"]


# ------------------------------------------------------------------ the labels come first, the names fill the room left
def test_the_control_labels_come_before_the_names() -> None:
    labels = [element("Uno"), element("Dos")]

    assert screen_words(window("Bariloche", elements=labels), LIMITS) == ["Uno", "Dos", "Bariloche"]


def test_no_name_is_added_when_the_labels_already_fill_the_room() -> None:
    labels = [element("Uno"), element("Dos"), element("Tres"), element("Cuatro")]

    assert screen_words(window("Bariloche", elements=labels), LIMITS) == ["Uno", "Dos", "Tres", "Cuatro"]


def test_a_name_that_is_already_a_label_is_not_taken_twice() -> None:
    assert screen_words(window("Bariloche", elements=[element("Bariloche")]), LIMITS) == ["Bariloche"]


def test_no_section_grounds_no_name() -> None:
    assert screen_words(window("Bariloche"), limits_from({})) == []


def test_no_more_than_the_maximum_number_of_names_is_taken() -> None:
    limits = ScreenWordLimits(kinds=frozenset({"button"}), max_labels=10, min_characters=3,
                              max_characters=32, max_names=2, name_min_letters=4)

    assert screen_words(window("Bariloche", "Madrid", "Lisboa"), limits) == ["Bariloche", "Madrid"]


# ------------------------------------------------------------------ the bounds are data
def test_the_name_bounds_are_read_from_the_settings() -> None:
    limits = limits_from({"kinds": ["button"], "max_labels": 4, "min_characters": 3, "max_characters": 32,
                          "names": {"max": 5, "min_letters": 6}})

    assert (limits.max_names, limits.name_min_letters) == (5, 6)


def test_the_product_grounds_names_with_the_shipped_settings() -> None:
    limits = configured_limits()

    assert limits.max_names > 0 and limits.name_min_letters > 0


def test_the_site_catalogue_names_chess_only_by_address_in_both_languages() -> None:
    from transcription.bias import site_names

    for code in ("es", "en"):
        names = site_names(code)

        assert "chess.com" in names
        assert "chess" not in names
