from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.actions import Action, parse_line
from runtime.judging.completion import SELECT_FIRST
from runtime.result import DONE, Result
from runtime.snapshot import Element, Snapshot
from runtime.world import store
from runtime.world.schema import App, Request, Skill, World

from .desk import NOTES, Desk, DeskSession, Planner, ask

TITLE = "make the title bold"
BOLD = 'checkbox "Bold (⌘B)"'
BUNDLE = NOTES["bundle_id"]


@pytest.fixture(autouse=True)
def world_file(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("AIRFLOW_WORLD", "1")
    monkeypatch.setenv("AIRFLOW_WORLD_FILE", str(tmp_path / "world.yaml"))


class Editor(Desk):
    """A document whose Bold turns on although nothing is selected, as it does for what is typed next."""

    def __init__(self) -> None:
        super().__init__()
        self.app, self.is_bold = NOTES, False

    def screen(self) -> Snapshot:
        return Snapshot(dict(NOTES), "Letter", [
            Element(1, "AXCheckBox", "checkbox", "Bold (⌘B)", handle="bold", selected=self.is_bold),
            Element(2, "AXTextArea", "textarea", "Document", handle="text", focused=True)])

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        self.is_bold = self.is_bold != (action.target == 1)

        return Result(DONE, action.line(), app=NOTES["name"], label="Bold (⌘B)" if action.target == 1 else "")


class Watching(Planner):
    def __init__(self, replies: list[str]) -> None:
        super().__init__(replies)
        self.histories: list[list[str]] = []

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str], notes: list[str] | None = None,
             system: str | None = None) -> Iterator[Action]:
        self.histories.append(list(history))
        yield from super().plan(lang, transcript, snap, history, notes, system)


def turns(planner: Planner) -> int:
    """How many turns planned the task: naming what was learned is one more request, with its own instructions."""
    return sum(not system for _, _, system in planner.requests)


def remember_the_empty_press() -> None:
    skill = Skill("notes bold on", BUNDLE, (parse_line(f"press {BOLD}"),), expects=(f"{BOLD} on",), wins=2)
    request = Request(TITLE, "en", (parse_line('run "notes bold on"'),), wins=2)
    store.update(lambda _: World({BUNDLE: App(BUNDLE, "Notes")}, {skill.name: skill}, (request,)))


@pytest.mark.parametrize("press", ["press #1", f"press {BOLD}"])
def test_a_format_pressed_with_nothing_selected_is_not_taken_for_done(press: str) -> None:
    report, desk, planner = ask(TITLE, [f"{press}\ndone", 'select_text "Trip to Lima"\npress #1', "done"], desk=Editor())

    assert report.finished and turns(planner) == 3
    assert [line.split(" ")[0] for line in desk.ran] == ["press", "select_text", "press"]


def test_the_user_may_have_selected_the_text_so_a_second_done_ends_it_and_nothing_is_learned() -> None:
    report, desk, planner = ask(TITLE, ["press #1", "done", "done"], desk=Editor())

    assert report.finished and desk.is_bold and turns(planner) == 3
    assert store.load() == World()


def test_a_text_that_was_selected_first_ends_at_once_and_is_learned() -> None:
    report, _, planner = ask(TITLE, ['select_text "Trip to Lima"\npress #1', "done"], desk=Editor())

    assert report.finished and turns(planner) == 2
    assert store.load().skills


def test_turning_a_format_on_ends_at_once() -> None:
    report, _, planner = ask("turn on bold", ["press #1", "done"], desk=Editor())

    assert report.finished and turns(planner) == 2


def test_an_empty_press_that_was_learned_before_is_neither_run_again_nor_offered() -> None:
    remember_the_empty_press()

    report, desk, planner = ask(TITLE, ['select_text "Trip to Lima"\npress #1', "done"], desk=Editor())

    assert report.finished and desk.ran[0].startswith("select_text")
    assert not any("notes bold on" in note for note in planner.requests[0][1])


def test_a_learned_press_still_turns_a_format_on() -> None:
    remember_the_empty_press()

    _, _, planner = ask("please switch bold on", ['run "notes bold on"\ndone'], desk=Editor())

    assert any("notes bold on" in note for note in planner.requests[0][1])


def test_the_reason_is_told_to_the_planner_once() -> None:
    planner = Watching(["press #1", "done", "done"])

    DeskSession(Editor(), planner).handle(TITLE, "en")

    assert [history.count(SELECT_FIRST) for history in planner.histories[:3]] == [0, 0, 1]
