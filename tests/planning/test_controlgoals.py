from runtime.axtree import Element, Snapshot
from runtime.progress.goals import Outcome, parse_goal
from runtime.progress.tracker import UNOBSERVABLE, Progress
from runtime.session import Report


def snapshot(*elements: Element, texts: list[str] | None = None) -> Snapshot:
    return Snapshot(app={"bundle_id": "test", "pid": 1}, elements=list(elements), texts=texts or [])


def slider(index: int, label: str, value: str, **extra: object) -> Element:
    return Element(index, "AXSlider", "slider", label, value=value, **extra)


def option(index: int, label: str, value: str, kind: str = "combobox", **extra: object) -> Element:
    role = {"combobox": "AXComboBox", "popup": "AXPopUpButton", "menubutton": "AXMenuButton"}[kind]

    return Element(index, role, kind, label, value=value, **extra)


def test_parse_goal_reads_the_benchmark_red_slider_phrase_in_both_languages() -> None:
    english = parse_goal("in the color viewer, set the Red slider to 200", "en")
    spanish = parse_goal("en el visor de color, poné el control deslizante Red en 200", "es")

    assert english is not None and english.control is not None
    assert english.control.kind.name == "SLIDER"
    assert (english.control.name, english.control.expected) == ("red", "200")
    assert spanish is not None and spanish.control is not None
    assert (spanish.control.name, spanish.control.expected) == ("red", "200")


def test_parse_goal_accepts_spanish_slider_voseo_and_infinitive() -> None:
    voseo = parse_goal("poné el control deslizante Volumen en 75", "es")
    infinitive = parse_goal("ajustar el control deslizante Brillo a 40", "es")

    assert voseo is not None and voseo.control is not None
    assert (voseo.control.name, voseo.control.expected) == ("volumen", "75")
    assert infinitive is not None and infinitive.control is not None
    assert (infinitive.control.name, infinitive.control.expected) == ("brillo", "40")


def test_parse_goal_accepts_synthetic_english_named_slider_tasks() -> None:
    set_goal = parse_goal("set the Volume slider to 75", "en")
    drag_goal = parse_goal("drag the Zoom slider to 150", "en")

    assert set_goal is not None and set_goal.control is not None
    assert (set_goal.control.name, set_goal.control.expected) == ("volume", "75")
    assert drag_goal is not None and drag_goal.control is not None
    assert (drag_goal.control.name, drag_goal.control.expected) == ("zoom", "150")


def test_parse_goal_reads_the_benchmark_select_only_phrase_in_both_languages() -> None:
    english = parse_goal("choose Huckleberry as the Favorite Fruit", "en")
    spanish = parse_goal("en Favorite Fruit elegí Huckleberry", "es")

    assert english is not None and english.control is not None
    assert english.control.kind.name == "OPTION"
    assert (english.control.name, english.control.expected) == ("favorite fruit", "huckleberry")
    assert spanish is not None and spanish.control is not None
    assert (spanish.control.name, spanish.control.expected) == ("favorite fruit", "huckleberry")


def test_parse_goal_accepts_spanish_select_only_voseo_and_infinitive() -> None:
    voseo = parse_goal("seleccioná Manzana en el selector Fruta", "es")
    infinitive = parse_goal("elegir Huckleberry en Favorite Fruit", "es")

    assert voseo is not None and voseo.control is not None
    assert (voseo.control.name, voseo.control.expected) == ("selector fruta", "manzana")
    assert infinitive is not None and infinitive.control is not None
    assert (infinitive.control.name, infinitive.control.expected) == ("favorite fruit", "huckleberry")


def test_parse_goal_accepts_synthetic_english_select_only_tasks() -> None:
    english = parse_goal("in the Shipping Method, select Express", "en")

    assert english is not None and english.control is not None
    assert (english.control.name, english.control.expected) == ("shipping method", "express")


def test_parse_goal_never_matches_multi_step_dictation_menu_or_unnamed_commands() -> None:
    commands = [
        ("en", "open the page and set the Red slider to 200"),
        ("es", "abrí la página y poné el control deslizante Red en 200"),
        ("en", "type set the Red slider to 200"),
        ("en", "set the slider to 200"),
        ("es", "poné el control deslizante en 200"),
        ("en", "in the View menu, choose Reset"),
        ("es", "en el menú View elegí Reset"),
        ("en", "choose frutilla in the list"),
        ("es", "elegí frutilla en la lista"),
        ("en", "choose Huckleberry as the Favorite Fruit and close"),
        ("es", "elegí Huckleberry en Favorite Fruit y cerrá"),
        ("en", "in the color viewer, set the Red slider to 200; close it"),
    ]

    assert [parse_goal(command, language) for language, command in commands] == [None] * len(commands)


def test_slider_goal_is_reached_only_when_the_unique_control_shows_the_number() -> None:
    goal = parse_goal("in the color viewer, set the Red slider to 200", "en")

    assert goal is not None
    assert goal.inspect(snapshot(slider(1, "Red", "200"))) == Outcome.REACHED
    assert goal.inspect(snapshot(slider(1, "Red", "200.0"))) == Outcome.REACHED
    assert goal.inspect(snapshot(slider(1, "Red", "199"))) == Outcome.PENDING


def test_slider_goal_is_pending_while_the_target_is_not_visible_or_named_differently() -> None:
    goal = parse_goal("set the Red slider to 200", "en")

    assert goal is not None
    assert goal.inspect(snapshot()) == Outcome.PENDING
    assert goal.inspect(snapshot(Element(1, "AXButton", "button", "Open"))) == Outcome.PENDING
    assert goal.inspect(snapshot(slider(1, "Red channel", "200"))) == Outcome.PENDING
    assert goal.inspect(snapshot(slider(1, "Red", "200", offscreen=True))) == Outcome.PENDING


def test_slider_goal_fails_safe_when_the_control_is_ambiguous_secure_or_unreadable() -> None:
    goal = parse_goal("set the Red slider to 200", "en")

    assert goal is not None
    assert goal.inspect(snapshot(slider(1, "Red", "200"), slider(2, "Red", "200"))) == Outcome.UNKNOWN
    assert goal.inspect(snapshot(slider(1, "Red", "200", secure=True))) == Outcome.UNKNOWN
    assert goal.inspect(snapshot(Element(1, "AXSecureTextField", "securefield", "Red"))) == Outcome.UNKNOWN
    assert goal.inspect(snapshot(slider(1, "Red", ""))) == Outcome.UNKNOWN
    assert goal.inspect(snapshot(slider(1, "Red", "about 200"))) == Outcome.UNKNOWN


def test_option_goal_is_reached_only_when_the_unique_control_holds_the_option() -> None:
    goal = parse_goal("choose Huckleberry as the Favorite Fruit", "en")

    assert goal is not None
    assert goal.inspect(snapshot(option(1, "Favorite Fruit", "Huckleberry"))) == Outcome.REACHED
    assert goal.inspect(snapshot(option(1, "Favorite Fruit", "Choose a Fruit"))) == Outcome.PENDING
    assert goal.inspect(snapshot(option(1, "Favorite Fruit", "Huckleberry", kind="popup"))) == Outcome.REACHED
    assert goal.inspect(snapshot(option(1, "Favorite Fruit", "Huckleberry", kind="menubutton"))) == Outcome.REACHED


def test_option_goal_is_pending_while_the_target_is_not_visible() -> None:
    goal = parse_goal("en Favorite Fruit elegí Huckleberry", "es")

    assert goal is not None
    assert goal.inspect(snapshot()) == Outcome.PENDING
    assert goal.inspect(snapshot(Element(1, "AXButton", "button", "Favorite Fruit"))) == Outcome.PENDING


def test_option_goal_never_matches_page_text_or_a_different_label() -> None:
    goal = parse_goal("choose Huckleberry as the Favorite Fruit", "en")
    page = snapshot(
        Element(1, "AXStaticText", "text", "Huckleberry"),
        option(2, "Other Fruit", "Huckleberry"),
        texts=["Favorite Fruit", "Huckleberry"],
    )

    assert goal is not None
    assert goal.inspect(page) == Outcome.PENDING


def test_option_goal_fails_safe_when_the_control_is_ambiguous_secure_or_empty() -> None:
    goal = parse_goal("choose Huckleberry as the Favorite Fruit", "en")

    assert goal is not None
    assert goal.inspect(snapshot(
        option(1, "Favorite Fruit", "Huckleberry"),
        option(2, "Favorite Fruit", "Huckleberry"),
    )) == Outcome.UNKNOWN
    assert goal.inspect(snapshot(option(1, "Favorite Fruit", "Huckleberry", secure=True))) == Outcome.UNKNOWN
    assert goal.inspect(snapshot(option(1, "Favorite Fruit", ""))) == Outcome.UNKNOWN


def test_a_control_goal_does_not_block_opening_the_target_and_finishes_on_reached() -> None:
    goal = parse_goal("in the color viewer, set the Red slider to 200", "en")
    report = Report(lang="en", transcript="in the color viewer, set the Red slider to 200")
    progress = Progress(report, [], goal)

    assert progress.observe(snapshot())

    assert not report.error and not report.finished

    assert not progress.observe(snapshot(slider(1, "Red", "200")))
    assert report.finished and not report.error


def test_an_ambiguous_control_goal_reports_unobservable() -> None:
    goal = parse_goal("set the Red slider to 200", "en")
    report = Report(lang="en", transcript="set the Red slider to 200")
    progress = Progress(report, [], goal)

    assert not progress.observe(snapshot(slider(1, "Red", "200"), slider(2, "Red", "200")))

    assert report.error == UNOBSERVABLE and not report.finished


def test_plain_clicks_and_text_selection_never_become_option_goals() -> None:
    commands = [
        ("es", "tocá ofertas en Mercado Libre"),
        ("es", "en Notas apretá Guardar"),
        ("es", "marcá el texto en Pages"),
        ("es", "seleccioná todo en TextEdit"),
        ("en", "select all in Notes"),
        ("en", "set the . slider to 42"),
        ("en", "choose Express as Shipping. Close the window"),
    ]

    for language, command in commands:
        assert parse_goal(command, language) is None, command


def test_named_options_can_contain_conjunctions_before_the_control_name() -> None:
    english = parse_goal("choose Brightness and Contrast as the Profile", "en")
    spanish = parse_goal("en el campo E-mail elegí Trabajo", "es")

    assert english is not None and english.control is not None
    assert english.control.expected == "brightness and contrast"
    assert spanish is not None and spanish.control is not None
    assert spanish.control.name == "campo e-mail"


def test_a_spanish_slider_named_with_a_preposition_is_the_one_with_that_name() -> None:
    commands = ["poné el control deslizante de volumen en 30", "ajustá el slider del volumen a 30",
                "arrastrá el deslizante de la opacidad hasta 30", "poné el control deslizante Desenfoque en 30"]
    goals = [parse_goal(command, "es") for command in commands]

    assert [goal.control.name for goal in goals] == ["volumen", "volumen", "opacidad", "desenfoque"]
    assert goals[0].inspect(snapshot(slider(1, "Volumen", "30"))) == Outcome.REACHED
