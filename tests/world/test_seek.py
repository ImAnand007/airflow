from __future__ import annotations

from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.result import DONE, FAILED, STOPPED
from runtime.snapshot import Element, Snapshot
from runtime.world import limits
from runtime.world.perform import Performer
from runtime.world.schema import App, Outcome, Skill, World

from .mac import FINDER, NOTES, Mac, control, screen, skill

SAFARI = "com.apple.Safari"
SECTIONS = ("General", "Sound", "Focus", "Displays", "Keyboard", "Printers")


def rows(*names: str) -> list[Element]:
    return [control(f'row "{name}"') for name in names]


class List:
    """A list that shows one page of its rows at a time, as an app that only exposes the rows in view."""

    def __init__(self, mac: Mac, pages: list[Snapshot], shown: int = 0) -> None:
        self.mac, self.pages, self.shown = mac, pages, shown
        self.turned: list[str] = []
        self.held: list[object] = []

    def turn(self, direction: str) -> bool:
        place = self.shown + (1 if direction == "down" else -1)
        if not 0 <= place < len(self.pages):
            return False
        self.shown = place
        self.turned.append(direction)
        self.mac.coming = [(self.mac.now + 0.1, self.pages[place])]
        return True

    def around(self, handles: list[object]) -> list[List]:
        self.held = list(handles)
        return [self] if handles else []


def sidebar(shown: int = 0, **state) -> tuple[Mac, List]:
    pages = [screen('button "Help"', *rows(*SECTIONS[start:start + 2]), **state) for start in (0, 2, 4)]
    mac = Mac(pages[shown])

    return mac, List(mac, pages, shown)


def run(mac: Mac, listed: List, new: Skill, app: str = FINDER) -> Outcome:
    world = World({app: App(app, "App")}, {new.name: new})
    performer = Performer(mac, mac.look, mac.pump, lambda: mac.now, mac.stopped, areas_around=listed.around)

    return performer.perform(parse_line('run "new"'), world, "en")


@pytest.mark.parametrize(("shown", "name", "turned"), [
    (0, "Printers", ["down", "down"]), (2, "General", ["up", "up"]), (1, "Sound", ["down", "up", "up"])])
def test_a_row_further_down_or_up_its_list_is_scrolled_to_and_pressed(shown: int, name: str, turned: list[str]) -> None:
    mac, listed = sidebar(shown)

    outcome = run(mac, listed, skill(f'press row "{name}"'))

    assert (outcome.result.status, mac.ran, listed.turned) == (DONE, [f'press row "{name}"'], turned)
    assert all(str(handle).startswith("row") for handle in listed.held)


def test_a_list_that_holds_still_is_scrolled_before_a_first_step_is_given_up() -> None:
    mac, listed = sidebar()

    run(mac, listed, skill('press row "Printers"'))

    assert mac.now < limits.FIRST_STEP.still + 2 * limits.SETTLE_SECONDS


def test_what_scrolling_brought_up_is_not_the_effect_of_the_last_step() -> None:
    mac, listed = sidebar()

    outcome = run(mac, listed, skill('press button "Help"', 'press row "Focus"'))

    assert mac.ran == ['press button "Help"', 'press row "Focus"']
    assert outcome.steps[0].appeared == ()


def test_a_link_further_down_a_page_is_scrolled_to_with_the_scroll_of_the_executor() -> None:
    top, bottom = (screen(control(f'link "{name}"', in_web=True)) for name in ("Home", "Contact"))
    for page in (top, bottom):
        page.app["bundle_id"] = SAFARI
    mac = Mac(top)
    mac.on("scroll down", (0.1, bottom))

    outcome = run(mac, List(mac, []), skill('press link "Contact"', app=SAFARI), SAFARI)

    assert outcome.result.ok
    assert mac.ran == ["scroll down", 'press link "Contact"']


@pytest.mark.parametrize(("line", "state"), [
    ('press button "Printers"', {}),
    ('type textfield "Printers" "x"', {}),
    ('key enter on row "Printers"', {}),
    ('press row "Delete everything"', {}),
    ('press row "Printers"', {"dialog": "sheet"}),
    ('press row "Printers"', {"context_menu": True}),
    ('press row "Printers"', {"stats": {"window": {"truncated": "time"}}}),
])
def test_only_content_without_a_risk_on_a_whole_and_uncovered_screen_is_scrolled_to(line: str, state: dict) -> None:
    mac, listed = sidebar(**state)

    outcome = run(mac, listed, skill(line))

    assert (outcome.result.status, listed.turned, mac.ran) == (FAILED, [], [])


def test_a_screen_that_still_changes_is_not_scrolled() -> None:
    mac, listed = sidebar()
    mac.coming = [(0.2 * moment, screen(*rows("General", f"Loading {moment}"))) for moment in range(1, 40)]

    run(mac, listed, skill('press row "Printers"'))

    assert listed.turned == []


def test_a_row_that_is_nowhere_is_looked_for_once_and_fails_as_it_did() -> None:
    mac, listed = sidebar()
    still = Mac(mac.shown)

    missed = run(mac, listed, skill('press row "Bluetooth"'))

    assert missed == replace(run(still, List(still, []), skill('press row "Bluetooth"')), result=missed.result)
    assert missed.result.detail == ('step 1 of 1, press row "Bluetooth": its control is not on the screen. '
                                    'Already ran: nothing')
    assert (listed.turned, missed.is_at_fault) == (["down", "down", "up", "up"], True)


def test_an_endless_list_is_left_after_a_few_pages() -> None:
    mac = Mac(screen(*rows("Item 0")))
    listed = List(mac, [screen(*rows(f"Item {page}")) for page in range(99)])

    assert run(mac, listed, skill('press row "Bluetooth"')).result.status == FAILED
    assert listed.turned == ["down"] * limits.MAX_PAGES_SOUGHT


def test_a_list_that_takes_the_request_and_does_not_move_is_asked_once_each_way() -> None:
    mac, listed = sidebar()
    listed.pages, listed.shown = [mac.shown] * 9, 4

    run(mac, listed, skill('press row "Printers"'))

    assert listed.turned == ["down", "up"]


def test_a_stop_ends_the_search() -> None:
    mac, listed = sidebar()
    mac.stop_at = 0.4

    outcome = run(mac, listed, skill('press row "Printers"'))

    assert (outcome.result.status, listed.turned, mac.ran) == (STOPPED, ["down"], [])


def test_another_app_in_front_ends_the_search() -> None:
    mac, listed = sidebar()
    listed.pages[1] = screen(*rows("Printers"), app=NOTES)

    outcome = run(mac, listed, skill('press row "Printers"'))

    assert (outcome.result.status, listed.turned, mac.ran) == (FAILED, ["down"], [])
