from __future__ import annotations

from runtime.axtree import Element
from runtime.savemenu import (SAVE_AS_SHORTCUT, SAVE_AS_WITH_OPTION_SHORTCUT, SAVE_SHORTCUT,
                              derived_save_as_shortcut, press, save_entry)


class Actions:
    def __init__(self, answer: object) -> None:
        self.answer = answer
        self.asked: list[tuple] = []

    def AXUIElementPerformAction(self, handle: object, action: str) -> object:
        self.asked.append((handle, action))

        return self.answer


class Accessibility:
    def __init__(self, answer: object) -> None:
        self.AS = Actions(answer)


def menu(label: str, shortcut: str, enabled: bool = True, handle: str | None = None) -> Element:
    return Element(1, "AXMenuItem", "menu", label, shortcut=shortcut, enabled=enabled, handle=handle)


def test_the_save_entry_is_the_option_variant_when_the_menu_reports_one():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Duplicate", SAVE_AS_SHORTCUT, handle="duplicate"),
                menu("File > Save As", SAVE_AS_WITH_OPTION_SHORTCUT, handle="save as")]

    entry = save_entry(elements)

    assert entry is not None and entry.label == "File > Save As"


def test_the_save_entry_is_the_plain_shift_command_when_the_menu_has_no_option_variant():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Save As", SAVE_AS_SHORTCUT, handle="save as")]

    entry = save_entry(elements)

    assert entry is not None and entry.label == "File > Save As"


def test_an_item_named_for_another_command_is_never_taken_as_save_as():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Duplicate", SAVE_AS_SHORTCUT, handle="duplicate")]

    assert save_entry(elements) is None


def test_the_apps_own_word_for_save_names_the_save_as_entry():
    elements = [menu("Archivo > Guardar", SAVE_SHORTCUT, handle="guardar"),
                menu("Archivo > Guardar como", SAVE_AS_SHORTCUT, handle="guardar como")]

    entry = save_entry(elements)

    assert entry is not None and entry.handle == "guardar como"


def test_the_duplicate_shortcut_is_never_chosen_when_the_menu_also_reports_the_option_variant():
    elements = [menu("File > Duplicate", SAVE_AS_SHORTCUT, handle="duplicate"),
                menu("File > Save As", SAVE_AS_WITH_OPTION_SHORTCUT, handle="save as")]

    entry = save_entry(elements)

    assert entry is not None and entry.handle == "save as"


def test_no_save_entry_is_found_without_a_save_as_shortcut():
    assert save_entry([menu("File > Save", SAVE_SHORTCUT, handle="save")]) is None
    assert save_entry([menu("Notes > About Notes", "")]) is None


def test_a_save_as_hidden_behind_the_option_key_is_the_option_shortcut():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Duplicate", SAVE_AS_SHORTCUT, handle="duplicate")]

    assert derived_save_as_shortcut(elements) == SAVE_AS_WITH_OPTION_SHORTCUT


def test_a_visible_save_as_item_is_used_before_deriving_the_option_shortcut():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Duplicate", SAVE_AS_SHORTCUT, handle="duplicate"),
                menu("File > Save As", SAVE_AS_WITH_OPTION_SHORTCUT, handle="save as")]

    assert derived_save_as_shortcut(elements) is None


def test_no_option_shortcut_is_derived_without_a_duplicate_entry():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save")]

    assert derived_save_as_shortcut(elements) is None


def test_a_disabled_duplicate_does_not_derive_the_option_shortcut():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Duplicate", SAVE_AS_SHORTCUT, enabled=False, handle="duplicate")]

    assert derived_save_as_shortcut(elements) is None


def test_an_unreadable_duplicate_does_not_derive_the_option_shortcut():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Duplicate", SAVE_AS_SHORTCUT, handle=None)]

    assert derived_save_as_shortcut(elements) is None


def test_an_unreadable_save_as_entry_is_not_chosen():
    elements = [menu("File > Save As", SAVE_AS_SHORTCUT, handle=None)]

    assert save_entry(elements) is None


def test_a_disabled_save_as_entry_is_not_chosen():
    elements = [menu("File > Save As", SAVE_AS_SHORTCUT, enabled=False, handle="save as")]

    assert save_entry(elements) is None


def test_a_press_the_app_accepted_is_a_success():
    accessibility = Accessibility(0)

    assert press(accessibility, "save as") is True
    assert accessibility.AS.asked == [("save as", "AXPress")]


def test_a_press_the_app_did_not_answer_in_time_is_still_a_success():
    assert press(Accessibility(-25204), "save as") is True


def test_a_press_that_failed_is_not_a_success():
    assert press(Accessibility(-25202), "save as") is False


def test_a_press_that_raised_is_not_a_success():
    class Broken:
        AS = None

    assert press(Broken(), "save as") is False
