from __future__ import annotations

from benchmark import seen

BOXES = [
    ("Acción", [100.0, 100.0, 200.0, 60.0]),
    ("Voz", [100.0, 200.0, 200.0, 60.0]),
    ("Planificador", [100.0, 300.0, 200.0, 60.0]),
]


def test_has_folds_case_and_accents():
    assert seen.check_has([("ACCION", [0.0, 0.0, 1.0, 1.0])], ["acción"]) == (True, "")


def test_has_accepts_a_listed_text_inside_a_longer_line():
    assert seen.check_has([("la voz de la máquina", [0.0, 0.0, 1.0, 1.0])], ["voz"]) == (True, "")


def test_has_names_the_text_the_screen_does_not_say():
    ok, why = seen.check_has(BOXES, ["Editor"])

    assert ok is False and why == "nothing on the screen says 'Editor'"


def test_has_is_empty_when_the_read_is_empty():
    ok, why = seen.check_has([], ["Hola"])

    assert ok is False and why == "nothing on the screen says 'Hola'"


def test_lacks_passes_when_none_of_the_texts_is_visible():
    assert seen.check_lacks(BOXES, ["Editor", "Menú"]) == (True, "")


def test_lacks_fails_when_one_is_still_visible():
    ok, why = seen.check_lacks(BOXES, ["Voz"])

    assert ok is False and why == "the screen still says 'Voz'"


def test_below_passes_when_the_first_is_lower_and_the_two_share_a_column():
    boxes = [("Uno", [100.0, 100.0, 200.0, 60.0]), ("Dos", [100.0, 300.0, 200.0, 60.0])]

    assert seen.check_below(boxes, ["Dos", "Uno"]) == (True, "")


def test_below_fails_naming_how_far_above_the_first_text_is():
    ok, why = seen.check_below(BOXES, ["Acción", "Voz"])

    assert ok is False and why == "'Acción' is not below 'Voz': it is 100 points above it"


def test_below_fails_when_the_two_do_not_overlap_horizontally():
    boxes = [("Uno", [0.0, 300.0, 40.0, 20.0]), ("Dos", [400.0, 100.0, 40.0, 20.0])]
    ok, why = seen.check_below(boxes, ["Uno", "Dos"])

    assert ok is False and why == "'Uno' is not below 'Dos': the two do not overlap horizontally"


def test_below_needs_a_third_of_the_narrower_box_to_overlap():
    enough = [("Dos", [0.0, 100.0, 300.0, 40.0]), ("Uno", [250.0, 300.0, 90.0, 40.0])]
    too_little = [("Dos", [0.0, 100.0, 300.0, 40.0]), ("Uno", [280.0, 300.0, 90.0, 40.0])]

    assert seen.check_below(enough, ["Uno", "Dos"]) == (True, "")
    ok, why = seen.check_below(too_little, ["Uno", "Dos"])
    assert ok is False and "do not overlap horizontally" in why


def test_right_of_passes_when_the_first_is_further_right_and_the_two_share_a_row():
    boxes = [("Uno", [100.0, 100.0, 100.0, 60.0]), ("Dos", [300.0, 100.0, 100.0, 60.0])]

    assert seen.check_right_of(boxes, ["Dos", "Uno"]) == (True, "")


def test_right_of_fails_naming_how_far_left_the_first_text_is():
    boxes = [("Uno", [100.0, 100.0, 100.0, 60.0]), ("Dos", [400.0, 100.0, 100.0, 60.0])]
    ok, why = seen.check_right_of(boxes, ["Uno", "Dos"])

    assert ok is False and why == "'Uno' is not to the right of 'Dos': it is 300 points to the left of it"


def test_right_of_fails_when_the_two_do_not_overlap_vertically():
    boxes = [("Uno", [300.0, 0.0, 100.0, 40.0]), ("Dos", [100.0, 300.0, 100.0, 40.0])]
    ok, why = seen.check_right_of(boxes, ["Uno", "Dos"])

    assert ok is False and why == "'Uno' is not to the right of 'Dos': the two do not overlap vertically"


def test_a_relation_names_the_text_the_screen_does_not_say():
    ok, why = seen.check_below(BOXES, ["Planificador", "Editor"])

    assert ok is False and why == "nothing on the screen says 'Editor'"


def test_a_relation_names_both_texts_when_neither_is_visible():
    ok, why = seen.check_right_of([], ["uno", "dos"])

    assert ok is False and why == "nothing on the screen says 'uno' or 'dos'"


def test_evaluate_runs_every_check_the_mapping_asks_for():
    boxes = [
        ("Acción", [100.0, 100.0, 120.0, 40.0]),
        ("Voz", [100.0, 200.0, 120.0, 40.0]),
        ("Editor", [300.0, 100.0, 120.0, 40.0]),
    ]
    spec = {"has": ["Voz"], "lacks": ["Menú"], "below": ["Voz", "Acción"], "right_of": ["Editor", "Acción"]}

    assert seen.evaluate(boxes, spec) == (True, "")


def test_evaluate_stops_at_the_first_check_that_fails():
    boxes = [("Acción", [100.0, 100.0, 120.0, 40.0])]
    ok, why = seen.evaluate(boxes, {"has": ["Voz"], "lacks": ["Acción"]})

    assert ok is False and why == "nothing on the screen says 'Voz'"


def test_an_empty_read_fails_has_and_passes_lacks():
    assert seen.evaluate([], {"has": ["Hola"]}) == (False, "nothing on the screen says 'Hola'")
    assert seen.evaluate([], {"lacks": ["Hola"]}) == (True, "")
