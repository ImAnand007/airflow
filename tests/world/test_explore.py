from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.binding import Binding
from runtime.result import DONE, FAILED, Result
from runtime.snapshot import Element, Snapshot
from runtime.world.explore import MAX_VISITS, asks_to_learn, explore

APP = "com.apple.ActivityMonitor"
IGNORED = "ignored"                 # the press was delivered and the tab did not open
PANES = {"CPU": [("button", "Sample")], "Memory": [("button", "Free Memory"), ("row", "Private project")],
         "Disk": [("checkbox", "Show reads")]}


class Screen:
    """An app with one group of tabs: its reader, its executor and its clock."""

    def __init__(self, panes: dict[str, list[tuple[str, str]]], shown: str, **options: object) -> None:
        self.panes, self.shown = panes, shown
        self.window = str(options.get("window", "Activity Monitor"))
        self.kind, self.subrole = options.get("tab", ("tab", ""))
        self.url, self.in_web = str(options.get("url", "")), bool(options.get("in_web", False))
        self.seconds_per_press = float(options.get("seconds_per_press", 0.0))
        self.app, self.surface, self.dialog = APP, "window", ""
        self.pressed: list[str] = []
        self.now, self.is_stopped = 0.0, False
        self.on_press = lambda label: None
        self.extra: list[Element] = []

    def look(self) -> Snapshot:
        tabs = [Element(0, "AXTab", self.kind, label, subrole=self.subrole, selected=label == self.shown,
                        in_web=self.in_web) for label in self.panes]
        shown = [Element(0, "AXButton", kind, label) for kind, label in self.panes.get(self.shown, [])]
        elements = [replace(element, id=number) for number, element in enumerate(tabs + shown + self.extra, start=1)]

        return Snapshot({"bundle_id": self.app, "pid": 7, "name": "App"}, self.window, elements,
                        dialog=self.dialog, binding=Binding(self.surface, url=self.url))

    def run(self, action, snapshot, lang_code) -> Result:
        label = snapshot.get(action.target).label
        self.pressed.append(label)
        self.now += self.seconds_per_press
        outcome = self.on_press(label)
        if outcome in (FAILED, IGNORED):
            return Result(FAILED if outcome == FAILED else DONE, action.line())

        self.shown = label
        return Result(DONE, action.line())

    def pump(self, seconds: float) -> None:
        self.now += seconds

    def explore(self, app: str = APP) -> dict[str, tuple[str, ...]]:
        return explore(self, self.look, self.pump, lambda: self.is_stopped, app, clock=lambda: self.now)


def test_every_tab_is_visited_and_the_first_one_is_open_again() -> None:
    screen = Screen(PANES, "CPU")

    effects = screen.explore()

    assert screen.pressed == ["Memory", "Disk", "CPU"]
    assert effects == {'press tab "Memory"': ('button "Free Memory"',), 'press tab "Disk"': ('checkbox "Show reads"',),
                       'press tab "CPU"': ('button "Sample"',)}


class SplitScreen(Screen):
    """An app with a second group of tabs, which stays as it was left when the first one changes."""

    LAYOUTS = {"List": "Sort", "Grid": "Zoom"}
    layout = "List"

    def look(self) -> Snapshot:
        self.extra = [Element(0, "AXTab", "tab", label, selected=label == self.layout) for label in self.LAYOUTS]
        self.extra.append(Element(0, "AXButton", "button", self.LAYOUTS[self.layout]))
        return super().look()

    def run(self, action, snapshot, lang_code) -> Result:
        pane, label = self.shown, snapshot.get(action.target).label
        result = super().run(action, snapshot, lang_code)
        if label in self.LAYOUTS:
            self.shown, self.layout = pane, label
        return result


def test_a_tab_is_never_credited_with_what_a_tab_of_another_group_brought_up() -> None:
    screen = SplitScreen(PANES, "CPU")

    effects = screen.explore()

    assert effects['press tab "Grid"'] == ('button "Zoom"',)
    assert (screen.shown, screen.layout) == ("CPU", "List")


def test_a_tab_that_did_not_open_is_not_credited_with_what_the_app_did_meanwhile() -> None:
    screen = Screen(PANES, "CPU")

    def ignore(label: str) -> str:
        screen.extra = [Element(0, "AXButton", "button", "Update now")]
        return IGNORED

    screen.on_press = ignore

    assert screen.explore() == {}


def test_the_radio_buttons_of_a_tab_group_are_tabs() -> None:
    screen = Screen(PANES, "CPU", tab=("radio", "AXTabButton"))

    assert 'press radio "Memory"' in screen.explore()


@pytest.mark.parametrize("kind", ["radio", "popup", "button", "menubutton", "checkbox"])
def test_a_control_that_is_not_a_tab_is_never_pressed(kind: str) -> None:
    screen = Screen(PANES, "CPU", tab=(kind, ""))

    assert screen.explore() == {}
    assert screen.pressed == []


def test_nothing_is_pressed_when_no_open_tab_says_where_to_return() -> None:
    screen = Screen(PANES, "")

    assert screen.explore() == {}
    assert screen.pressed == []


@pytest.mark.parametrize(("tab", "window"), [
    ("notes.txt", "notes.txt - Editor"), ("schema.py, preview", "schema.py - Project"), ("offer.pdf", "Reader")])
def test_tabs_named_like_files_are_documents_and_stay_untouched(tab: str, window: str) -> None:
    screen = Screen({tab: [], "Private": [("button", "Bold")]}, tab, window=window)

    assert screen.explore() == {}
    assert screen.pressed == []


@pytest.mark.parametrize(("tab", "window"), [("Quarterly rep…", "Quarterly report"), ("Budget (edited)", "Budget")])
@pytest.mark.parametrize("surface", ["textarea", "canvas"])
def test_tabs_that_name_a_window_to_write_or_draw_in_are_documents(tab: str, window: str, surface: str) -> None:
    screen = Screen({tab: [], "Private": [("button", "Bold")]}, tab, window=window)
    screen.extra = [Element(0, "", surface, "Body")]

    assert screen.explore() == {}
    assert screen.pressed == []


def test_a_box_to_write_in_does_not_make_documents_of_the_tabs() -> None:
    screen = Screen(PANES, "CPU")
    screen.extra = [Element(0, "", "textarea", "Comment")]

    assert len(screen.explore()) == 3


def test_what_a_tab_shows_of_the_user_is_not_kept() -> None:
    accounts = [("button", "Add"), ("button", "Balance $5,230.10"), ("button", "Call +54 11 5555 1234")]
    screen = Screen({**PANES, "Accounts": accounts}, "CPU")

    assert screen.explore()['press tab "Accounts"'] == ('button "Add"',)


def test_a_window_named_after_its_open_section_is_still_visited() -> None:
    screen = Screen(PANES, "CPU", window="CPU")

    assert len(screen.explore()) == 3


@pytest.mark.parametrize(("is_inside", "visited"), [(False, 0), (True, 3)])
def test_tabs_around_a_page_are_pages_and_the_tabs_of_a_page_are_its_own(is_inside: bool, visited: int) -> None:
    screen = Screen(PANES, "CPU", url="https://example.com", in_web=is_inside)

    assert len(screen.explore()) == visited


@pytest.mark.parametrize("app", ["com.apple.Safari", "com.apple.finder", ""])
def test_a_browser_or_an_app_that_is_not_in_front_is_left_alone(app: str) -> None:
    screen = Screen(PANES, "CPU")
    screen.app = app if app == "com.apple.Safari" else APP

    assert screen.explore(app) == {}
    assert screen.pressed == []


def test_a_risky_tab_is_never_pressed() -> None:
    screen = Screen({**PANES, "Delete": []}, "CPU")

    assert 'press tab "Delete"' not in screen.explore()
    assert "Delete" not in screen.pressed


def test_two_tabs_with_the_same_name_are_never_guessed_between() -> None:
    screen = Screen(PANES, "CPU")
    screen.extra = [Element(0, "AXTab", "tab", "Memory")]

    screen.explore()

    assert screen.pressed == ["Disk", "CPU"]


@pytest.mark.parametrize("label", ["Delete", ""])
def test_nothing_is_pressed_when_the_open_tab_could_not_be_opened_again(label: str) -> None:
    screen = Screen({**PANES, label: []}, label)

    assert screen.explore() == {}
    assert screen.pressed == []


def test_a_stop_ends_the_tour_at_once() -> None:
    screen = Screen(PANES, "CPU")
    screen.on_press = lambda label: setattr(screen, "is_stopped", True)

    assert screen.explore() == {}
    assert screen.pressed == ["Memory"]


def test_a_stop_before_the_start_presses_nothing() -> None:
    screen = Screen(PANES, "CPU")
    screen.is_stopped = True

    assert screen.explore() == {}
    assert screen.pressed == []


def test_another_app_in_front_ends_the_tour_without_a_press_in_it() -> None:
    screen = Screen(PANES, "CPU")
    screen.on_press = lambda label: setattr(screen, "app", "com.example.other")

    assert screen.explore() == {}
    assert screen.pressed == ["Memory"]


@pytest.mark.parametrize(("name", "change"), [("surface", "another window"), ("dialog", "sheet")])
def test_a_tab_that_brings_up_another_window_is_not_learned_and_ends_the_tour(name: str, change: str) -> None:
    screen = Screen(PANES, "CPU")
    screen.on_press = lambda label: setattr(screen, name, change)

    effects = screen.explore()

    assert effects == {}
    assert screen.pressed == ["Memory", "CPU"]


def test_a_tab_that_fails_to_open_is_not_learned_and_the_rest_are() -> None:
    screen = Screen(PANES, "CPU")
    screen.on_press = lambda label: FAILED if label == "Memory" else DONE

    assert list(screen.explore()) == ['press tab "Disk"', 'press tab "CPU"']


def test_the_number_of_visits_is_bounded() -> None:
    screen = Screen({f"Pane {number}": [] for number in range(30)}, "Pane 0")

    screen.explore()

    assert len(screen.pressed) == MAX_VISITS + 1
    assert screen.shown == "Pane 0"


def test_the_time_is_bounded_and_the_first_tab_is_still_opened_again() -> None:
    screen = Screen({f"Pane {number}": [] for number in range(12)}, "Pane 0", seconds_per_press=1.5)

    screen.explore()

    assert screen.shown == "Pane 0"
    assert len(screen.pressed) < 12
    assert screen.now <= 20


@pytest.mark.parametrize(("text", "lang"), [
    ("aprendé esta app", "es"), ("Aprende esta app.", "es"), ("aprender esta app", "es"),
    ("che, aprendé esta aplicación por favor", "es"), ("aprendé, eh, esta app", "es"), ("learn this app", "es"),
    ("Learn this app!", "en"), ("please learn this app", "en"), ("aprendé cómo funciona esta app", "es"),
    ("please " * 2000 + "learn this app", "en"),
])
def test_the_whole_sentence_asks_to_learn_the_app(text: str, lang: str) -> None:
    assert asks_to_learn(text, lang)


@pytest.mark.parametrize(("text", "lang"), [
    ("aprendé esta app y cerrala", "es"), ("no aprendas esta app", "es"), ("quiero que aprendas esta app", "es"),
    ("learn this app name", "en"), ("don't learn this app", "en"), ("", "en"), ("please", "en"),
    ("learn this app", "fr"), ("learn this app", "unknown"),
])
def test_any_other_sentence_does_not(text: str, lang: str) -> None:
    assert not asks_to_learn(text, lang)
