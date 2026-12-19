from __future__ import annotations

from training.eval_screen import Case, cases_of, is_name_heard, label_cases, named_in, screen_for, without_names
from training.eval_voices import hot_phrases

PHRASES = hot_phrases(["Safari", "Mercado Libre", "Notas"])


def case(text: str) -> Case:
    return Case({"id": "es-x", "text": text}, named_in(text, PHRASES))


def test_a_sentence_names_the_apps_and_sites_it_says():
    assert named_in("abrí Safari y Mercado Libre", PHRASES) == (("mercado", "libre"), ("safari",))


def test_only_recordings_that_name_something_are_checked():
    commands = [{"id": "a", "text": "abrí Safari"}, {"id": "b", "text": "mostrame la semana"}]

    assert [found.command["id"] for found in cases_of(commands, PHRASES)] == ["a"]


def test_every_spelling_of_a_name_leaves_the_static_list():
    assert without_names(["Notas", "notas", "abrí", "Safari"], (("notas",),)) == ["abrí", "Safari"]


def test_the_window_holds_the_names_and_no_other_label_the_sentence_says():
    labels = screen_for(case("abrí Safari y andá a descargas"), ["Descargas", "Favoritos"])

    assert labels == ["safari", "Favoritos"]


def test_a_name_counts_as_heard_only_when_every_name_is_in_the_transcript():
    named = case("abrí Safari y Mercado Libre")

    assert is_name_heard(named, "abri safari y mercado libre")
    assert not is_name_heard(named, "abri safari y mercado")


def test_an_in_app_command_is_about_the_last_part_of_its_expected_menu_item():
    commands = [{"id": "i", "text": "andá al cronómetro", "expect": {"menu_marked": ["visualización > cronómetro"]}},
                {"id": "a", "text": "abrí Safari", "expect": {"front_bundle": ["com.apple.Safari"]}}]

    assert [(found.command["id"], found.names) for found in label_cases(commands)] == [("i", (("cronometro",),))]
