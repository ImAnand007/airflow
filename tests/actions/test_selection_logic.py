import pytest

from runtime.selection import absent_detail, find_text, is_selection_matching, page_absent_detail, utf16_range


def test_an_exact_match_keeps_its_character_positions():
    assert find_text("hola mundo", "mundo") == (5, 5)


def test_an_exact_match_wins_over_an_earlier_case_insensitive_match():
    assert find_text("Hola hola", "hola") == (5, 4)


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("La palabra importante", "PALABRA"),
        ("El précio final", "PRÉCIO"),
        ("Primera línea. La segunda tiene una palabra importante.", "Palabra Importante"),
    ],
)
def test_case_does_not_have_to_match(value, text):
    start, length = find_text(value, text)

    assert value[start:start + length].lower() == text.lower()


@pytest.mark.parametrize(
    ("value", "text", "expected"),
    [
        ("palabra importante", "palabra   importante", "palabra importante"),
        ("palabra\nimportante", "palabra importante", "palabra\nimportante"),
        ("línea uno\nlínea dos", "línea uno\nlínea", "línea uno\nlínea"),
        ("palabra importante", "  palabra\timportante  ", "palabra importante"),
    ],
)
def test_runs_of_whitespace_match_each_other(value, text, expected):
    start, length = find_text(value, text)

    assert value[start:start + length] == expected


def test_regex_characters_in_the_asked_text_are_matched_literally():
    assert find_text("a.b axb", "a.b") == (0, 3)
    assert find_text("uno axb dos", "a.b") == (-1, 0)


def test_an_astral_character_counts_as_one_character_but_two_utf16_units():
    value = "Un 😀 emoji y después el précio final."
    start, length = find_text(value, "précio final")

    assert (start, length) == (24, 12)
    assert utf16_range(value, start, length) == (25, 12)


def test_an_astral_character_inside_the_selection_has_a_two_unit_length():
    value = "a😀b"

    assert utf16_range(value, 1, 1) == (1, 2)


def test_utf16_offsets_after_several_astral_characters_stay_aligned():
    value = "😀😀fin 😀fin"
    start, length = find_text(value, "fin")

    assert (start, length) == (2, 3)
    assert utf16_range(value, start, length) == (4, 3)
    assert utf16_range(value, 7, 3) == (10, 3)


def test_unmatched_text_reports_no_span():
    assert find_text("palabra importante", "no está") == (-1, 0)


def test_a_whitespace_only_query_matches_nothing():
    assert find_text("palabra importante", "   ") == (-1, 0)


def test_a_match_covers_the_accent_that_follows_the_letters():
    value = "El cafe\u0301 suena"

    assert find_text(value, "cafe") == (3, 5)
    assert find_text(value, "CAFE") == (3, 5)
    assert value[3:8] == "cafe\u0301"


def test_a_match_of_several_words_covers_a_trailing_accent():
    value = "El cafe\u0301 suena"

    assert find_text(value, "el   cafe") == (0, 8)


def test_a_match_covers_a_character_joined_to_the_one_before_it():
    assert find_text("a\u200db", "a") == (0, 3)


def test_a_failed_selection_reports_the_size_of_the_field_and_no_text():
    detail = absent_detail("Primera línea. La palabra importante.")

    assert "not in it" in detail and "characters" in detail
    assert "Primera" not in detail and "importante" not in detail


def test_words_on_the_page_point_at_copy_and_not_at_a_field():
    detail = page_absent_detail(["Augusta Ada King was born in 1815"], "Augusta Ada King")

    assert "on the page, not in a field" in detail
    assert 'copy "Augusta Ada King"' in detail


def test_words_that_are_not_on_screen_are_reported_as_such():
    detail = page_absent_detail(["otra cosa"], "Augusta Ada King")

    assert "not on screen as written" in detail
    assert 'copy "Augusta Ada King"' in detail


def test_words_across_a_run_of_whitespace_still_count_as_on_the_page():
    detail = page_absent_detail(["Augusta   Ada King"], "Augusta Ada King")

    assert "on the page, not in a field" in detail


def test_a_selection_that_reads_back_the_same_text_matches():
    value = "Primera línea. La palabra importante."

    assert is_selection_matching(value, (18, 18), "palabra importante")


def test_a_selection_matches_when_only_whitespace_differs():
    value = "palabra importante"

    assert is_selection_matching(value, (0, 18), "palabra\nimportante")


def test_a_selection_that_differs_from_the_span_does_not_match():
    value = "palabra importante"

    assert not is_selection_matching(value, (0, 18), "otra cosa")


def test_a_non_text_selection_does_not_match():
    assert not is_selection_matching("palabra", (0, 7), None)
    assert not is_selection_matching("palabra", (0, 7), b"palabra")
