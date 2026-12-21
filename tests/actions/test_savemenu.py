from __future__ import annotations

from runtime.axtree import Element
from runtime.savemenu import SAVE_AS_SHORTCUT, SAVE_SHORTCUT, press, save_entry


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


def test_the_save_entry_is_found_by_shortcut_in_the_first_document_menu():
    elements = [menu("Notes > About Notes", ""), menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Save As...", SAVE_AS_SHORTCUT, handle="save as")]

    entry = save_entry(elements)

    assert entry is not None and entry.label == "File > Save As..."


def test_the_save_entry_falls_back_to_save_when_save_as_is_disabled():
    elements = [menu("File > Save", SAVE_SHORTCUT, handle="save"),
                menu("File > Save As...", SAVE_AS_SHORTCUT, enabled=False, handle="save as")]

    entry = save_entry(elements)

    assert entry is not None and entry.label == "File > Save"


def test_no_save_entry_is_found_without_a_save_shortcut():
    assert save_entry([menu("Notes > About Notes", "")]) is None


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
