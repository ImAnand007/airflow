from dataclasses import replace

import pytest

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.chain import STALE_CHAIN
from runtime.executor import DONE, STALE, Result
from runtime.fast import config
from runtime.safety import StopFlag
from runtime.session import Report, Session


URL = "https://example.com/game"
DOCUMENT = Binding("window", (1,), "first", URL)


def _screen(second_handle: str = "second", focus: str = "first") -> Snapshot:
    names = ("first", second_handle, "third")
    fields = [
        Element(number, "AXTextField", "textfield", "Text", handle=name, focused=name == focus)
        for number, name in enumerate(names, 1)
    ]

    return Snapshot({"pid": 1, "bundle_id": "test.editor", "name": "Editor"}, elements=fields,
                    binding=DOCUMENT, scope="sheet")


class Reader:
    def pump(self, seconds: float) -> None:
        """Settle the fake screen without waiting."""
        return None


class Recorder:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.lines: list[str] = []
        self.target_app = ""
        self.new_tab = False

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        """Record the actions that reach the executor."""
        self.lines.append(action.line())

        return Result(DONE, action.line(), target_app=self.target_app, new_tab=self.new_tab)


class Failing(Recorder):
    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        self.lines.append(action.line())
        if action.line() == "press #2":
            return Result("failed", action.line(), "no such element")

        return Result(DONE, action.line())


class Detailed(Recorder):
    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        self.lines.append(action.line())

        return Result(DONE, action.line(), "the field now holds it")


class Planner:
    cloud = True
    last = None

    def __init__(self) -> None:
        self.turns: list[list[str]] = []

    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str],
             notes: list[str] | None = None) -> list[Action]:
        """Answer the turn after a reply ended: nothing is left to do."""
        self.turns.append(list(history))

        return parse("done")


class ChainSession(Session):
    def __init__(self, after: Snapshot, executor: Recorder | None = None) -> None:
        recorder = executor or Recorder()
        super().__init__(Planner(), recorder, reader=Reader(), log=lambda message: None)
        recorder.dry_run = False
        self.after = after

    def _window_only(self) -> Snapshot:
        return self.after

    def _read_front(self, heard: object) -> Snapshot:
        if self.ex.lines and self.ex.lines[-1] == "paste":
            return replace(self.after, texts=["Pasted text"])

        return self.after

    def _write(self, report: Report) -> None:
        self.report = report


def test_a_successful_action_tells_the_planner_what_it_did() -> None:
    session = ChainSession(_screen(), Detailed())

    session.handle("edit", "en", first_snap=_screen(), first_plan=parse("press #2"))

    assert 'press #2 (textfield "Text")   -> the field now holds it' in session.brain.turns[0]


def test_a_three_line_reply_with_a_shortcut_in_the_middle_runs_whole() -> None:
    session = ChainSession(_screen())

    session.handle("go to the site", "en", first_snap=_screen(),
                   first_plan=parse('key cmd+l\ntype "example.com"\nkey enter'))

    assert session.ex.lines == ["key cmd+l", 'type "example.com"', "key enter"]
    assert len(session.brain.turns) == 1


def test_a_reply_that_ends_in_done_finishes_without_another_call() -> None:
    session = ChainSession(_screen())

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse("paste\ndone"))

    assert report.finished and session.brain.turns == [] and session.ex.lines == ["paste"]


def test_an_id_line_is_stale_when_the_screen_moved_its_element() -> None:
    session = ChainSession(_screen(second_handle="moved"))

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse("key cmd+a\npress #2"))

    assert session.ex.lines == ["key cmd+a"]
    assert report.actions[-1]["status"] == STALE and not report.stopped


def test_a_failed_line_stops_the_reply() -> None:
    session = ChainSession(_screen(), Failing())

    session.handle("edit", "en", first_snap=_screen(), first_plan=parse("key cmd+a\npress #2\npress #3"))

    assert session.ex.lines == ["key cmd+a", "press #2"]


def test_a_reply_runs_the_named_number_of_lines_and_tells_the_planner_the_rest_was_not_run() -> None:
    limit = int(config()["chain_lines"])
    session = ChainSession(_screen())
    reply = "\n".join(f'type "{index}"' for index in range(1, limit + 3))

    session.handle("type it", "en", first_snap=_screen(), first_plan=parse(reply))

    assert len(session.ex.lines) == limit
    assert any(entry.startswith(f'type "{limit}"') for entry in session.brain.turns[0])
    left_over = [entry for entry in session.brain.turns[0] if entry.startswith(f'type "{limit + 1}"')]
    assert len(left_over) == 1 and "not run" in left_over[0]


def test_a_line_without_an_element_runs_when_the_same_app_is_in_front() -> None:
    session = ChainSession(_screen())

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse("key cmd+a\npaste"))

    assert session.ex.lines == ["key cmd+a", "paste"] and not report.stopped


def test_a_line_without_an_element_is_dropped_when_another_app_is_in_front() -> None:
    other = Snapshot({"pid": 2, "bundle_id": "test.other", "name": "Other"}, binding=Binding("other"))
    session = ChainSession(other)

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse("key cmd+a\npaste"))

    assert session.ex.lines == ["key cmd+a"]
    assert report.actions[-1]["status"] == STALE and not report.stopped
    assert f"paste   -> {STALE}: {STALE_CHAIN}" in session.brain.turns[0]


@pytest.mark.parametrize("path, kept", [("/Applications/Notes.app", True), ("/Applications/Other.app", False)])
def test_opening_an_app_only_allows_input_in_the_opened_app(path: str, kept: bool) -> None:
    after = Snapshot({"pid": 2, "name": "Notas", "bundle_id": "com.apple.Notes", "path": path},
                     binding=Binding("new"))
    recorder = Recorder()
    recorder.target_app = "/Applications/Notes.app"
    session = ChainSession(after, recorder)
    launch = 'open_app "Notes"'

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"{launch}\nkey cmd+n\ndone"))

    assert session.ex.lines == ([launch, "key cmd+n"] if kept else [launch])
    assert report.actions[-1]["status"] == ("done" if kept else STALE) and not report.stopped


@pytest.mark.parametrize("step, binding", [
    ("key cmd+a", DOCUMENT),
    ('open_url "https://example.com/next"', replace(DOCUMENT, page="next", url="https://example.com/next")),
])
def test_the_chain_continues_at_the_planned_destination(step: str, binding: Binding) -> None:
    session = ChainSession(replace(_screen(), binding=binding))

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"{step}\npaste\ndone"))

    assert report.finished
    assert session.ex.lines == [step, "paste"]


def test_the_chain_continues_after_a_redirect_on_the_same_site() -> None:
    after = replace(_screen(), binding=Binding("new", page="story", url="https://www.example.com/story/"))
    session = ChainSession(after)

    report = session.handle("edit", "en", first_snap=_screen(),
                            first_plan=parse('open_url "https://example.com/story"\npaste\ndone'))

    assert report.finished and session.ex.lines == ['open_url "https://example.com/story"', "paste"]


def test_the_chain_stops_when_the_page_lands_on_another_site() -> None:
    after = replace(_screen(), binding=Binding("new", page="other", url="https://elsewhere.test/other"))
    session = ChainSession(after)

    report = session.handle("edit", "en", first_snap=_screen(),
                            first_plan=parse('open_url "https://example.com/story"\npaste\ndone'))

    assert session.ex.lines == ['open_url "https://example.com/story"'] and report.actions[-1]["status"] == STALE


def _browser_page(page: str, address: str) -> Snapshot:
    return Snapshot({"pid": 3, "bundle_id": "com.apple.Safari", "name": "Safari",
                     "path": "/Applications/Safari.app"},
                    binding=Binding("tab", page=page, url=address))


def test_a_read_back_new_tab_in_front_lets_the_chain_continue() -> None:
    requested = "https://example.com/story"
    recorder = Recorder()
    recorder.new_tab = True
    session = ChainSession(_browser_page("story", requested), recorder)

    report = session.handle("open it in a new tab", "en", first_snap=_browser_page("game", URL),
                            first_plan=parse(f'open_url "{requested}" tab\npaste\ndone'))

    assert session.ex.lines == [f'open_url "{requested}" tab', "paste"] and not report.stopped


def test_the_chain_stops_when_a_new_tab_never_replaced_the_page_in_front() -> None:
    requested = "https://example.com/story"
    recorder = Recorder()
    recorder.new_tab = True
    before = _browser_page("game", URL)
    session = ChainSession(before, recorder)

    report = session.handle("open it in a new tab", "en", first_snap=before,
                            first_plan=parse(f'open_url "{requested}" tab\npaste\ndone'))

    assert session.ex.lines == [f'open_url "{requested}" tab'] and report.actions[-1]["status"] == STALE


def test_the_chain_stops_after_a_page_change_when_another_app_is_in_front() -> None:
    other = Snapshot({"pid": 2, "bundle_id": "test.other", "name": "Other"}, binding=Binding("other"))
    session = ChainSession(other)

    report = session.handle("edit", "en", first_snap=_screen(),
                            first_plan=parse('open_url "https://example.com/story"\npaste\ndone'))

    assert session.ex.lines == ['open_url "https://example.com/story"'] and report.actions[-1]["status"] == STALE


def test_a_reply_that_changes_a_tab_and_a_page_runs_whole() -> None:
    browser = Snapshot({"pid": 3, "bundle_id": "com.apple.Safari", "name": "Safari",
                        "path": "/Applications/Safari.app"},
                       binding=Binding("new", page="story", url="https://example.com/story"))
    session = ChainSession(browser)

    report = session.handle("open it in a tab and close it", "en", first_snap=browser,
                            first_plan=parse('tab new\nopen_url "https://example.com/story"\ntab close\ndone'))

    assert session.ex.lines == ["tab new", 'open_url "https://example.com/story"', "tab close"]
    assert not report.stopped and all(entry["status"] == "done" for entry in report.actions)


@pytest.mark.parametrize("queued", ["wait", 'answer "noted"'])
def test_a_line_that_names_no_element_is_never_dropped_by_the_chain_check(queued: str) -> None:
    session = ChainSession(_screen())

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"key cmd+t\n{queued}"))

    assert session.ex.lines == ["key cmd+t"] and not report.stopped
    assert all(entry["status"] != STALE for entry in report.actions)
