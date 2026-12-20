from dataclasses import replace

import pytest

from runtime.actions import Action, parse, parse_line
from runtime.activity import Activity, Page
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.chain import STALE_CHAIN, can_chain_points, repeat_key, unexpected_change
from runtime.executor import DONE, STALE, Result
from runtime.lang import fold
from runtime.longtask import MAX_REPEATS
from runtime.progress.tracker import STUCK, Progress
from runtime.routing import Request, Target, phrases
from runtime.safety import StopFlag
from runtime.session import Report, Session


URL = "https://example.com/game"
DOCUMENT = Binding("window", (1,), "first", URL)


def _screen(focus: str = "first") -> Snapshot:
    fields = [
        Element(number, "AXTextField", "textfield", "Text", handle=name, focused=name == focus)
        for number, name in enumerate(("first", "second", "third"), 1)
    ]

    return Snapshot({"pid": 1, "bundle_id": "test.editor", "name": "Editor"}, elements=fields,
                    binding=DOCUMENT, scope="sheet")


class Reader:
    def pump(self, seconds: float) -> None:
        """Settle the fake screen without waiting."""
        return None


class Recorder:
    dry_run = True

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.lines: list[str] = []

    def run(self, action: Action, snapshot: Snapshot, language: str) -> Result:
        """Record the actions that reach the executor."""
        self.lines.append(action.line())

        return Result(DONE, action.line())


class Planner:
    cloud = True
    last = None

    def __init__(self) -> None:
        self.turns: list[list[str]] = []

    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str],
             notes: list[str] | None = None) -> list[Action]:
        """Answer the round after a dropped line: nothing is left to do."""
        self.turns.append(list(history))

        return parse("done")


class ChainSession(Session):
    def __init__(self, after: Snapshot) -> None:
        recorder = Recorder()
        super().__init__(Planner(), recorder, reader=Reader(), log=lambda message: None)
        recorder.dry_run = False
        self.after = after

    def _window_only(self) -> Snapshot:
        return self.after

    def _read_front(self, heard: object) -> Snapshot:
        if self.ex.lines[-1] == "paste":
            return replace(self.after, texts=["Pasted text"])

        if self.ex.lines[-1] == "key cmd+n":
            return replace(self.after, window="New Note")

        return self.after

    def _write(self, report: Report) -> None:
        self.report = report


@pytest.mark.parametrize("after", [
    replace(_screen(), binding=replace(DOCUMENT, window="other")),
    replace(_screen(), binding=replace(DOCUMENT, page="duplicate")),
    replace(_screen(), binding=None),
    replace(_screen(), app={"pid": 2, "bundle_id": "test.editor"}),
    _screen("second"),
])
@pytest.mark.parametrize("queued", ["key return", "paste"])
def test_unexpected_changes_drop_the_queued_line_for_a_cloud_planner(after: Snapshot, queued: str) -> None:
    session = ChainSession(after)

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"key cmd+a\n{queued}"))

    assert session.ex.lines == ["key cmd+a"] and report.actions[-1]["status"] == STALE
    assert not report.stopped and f"{queued}   -> {STALE}: {STALE_CHAIN}" in session.brain.turns[0]


@pytest.mark.parametrize("queued", ['type "draft"', "key return", "paste"])
def test_new_window_with_unexpected_focus_drops_the_queued_input_for_a_cloud_planner(queued: str) -> None:
    """A new window in the requested app cannot establish the intended field."""
    before = replace(_screen(), scope="", binding=Binding("original"))
    after = replace(_screen("second"), scope="", window="New Note", binding=Binding("new"))
    session = ChainSession(after)

    report = session.handle("edit", "en", first_snap=before, first_plan=parse(f"key cmd+n\n{queued}"))

    assert session.ex.lines == ["key cmd+n"] and not report.stopped
    assert report.actions[-1]["status"] == STALE and report.actions[-1]["line"] == queued


@pytest.mark.parametrize("focus", ["first", "second", "third"])
def test_pressing_a_field_only_allows_paste_into_that_field(focus: str) -> None:
    session = ChainSession(_screen(focus))

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse("press #2\npaste\ndone"))

    assert session.ex.lines == (["press #2", "paste"] if focus == "second" else ["press #2"])
    assert report.actions[-1]["status"] == ("done" if focus == "second" else STALE) and not report.stopped


@pytest.mark.parametrize("name", ["Notes", "Other"])
def test_opening_an_app_only_allows_input_in_the_requested_app(name: str) -> None:
    after = Snapshot({"pid": 2, "name": name, "bundle_id": f"test.{name}"}, binding=Binding("new"))
    session = ChainSession(after)
    launch = 'open_app "Notes"'

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"{launch}\nkey cmd+n\ndone"))

    assert session.ex.lines == ([launch, "key cmd+n"] if name == "Notes" else [launch])
    assert report.actions[-1]["status"] == ("done" if name == "Notes" else STALE) and not report.stopped


@pytest.mark.parametrize("step, after", [
    ("key cmd+l", _screen()),
    ("key command+l", _screen()),
    ("key cmd+l", _screen("second")),
    ("key cmd+f", _screen("third")),
    ("key tab", _screen("third")),
    ("key shift+tab", _screen("second")),
    ("key cmd+n", replace(_screen(), binding=Binding("existing"))),
    ("key cmd+n", _screen()),
    ("tab next", replace(_screen(), binding=replace(DOCUMENT, page="second"))),
    ("tab previous", replace(_screen(), scope="context menu")),
    ("key cmd+t", replace(_screen(), dialog="dialog")),
    ("back", _screen("second")),
    ("forward", replace(_screen(), binding=replace(DOCUMENT, url="https://example.com/other"))),
    (f'open_url "{URL}"', _screen("second")),
    (f'open_url "{URL}"', replace(_screen(), context_menu=True)),
    ('open_app "Editor"', replace(_screen(), dialog="dialog")),
    ('open_path "~/Downloads"', Snapshot({"pid": 2, "bundle_id": "com.apple.finder"},
                                         window="Downloads", binding=Binding("unrelated"))),
])
def test_unverified_transitions_drop_the_queued_line_for_a_cloud_planner(step: str, after: Snapshot) -> None:
    session = ChainSession(after)

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"{step}\npaste"))

    assert session.ex.lines == [step] and report.actions[-1]["status"] == STALE
    assert not report.stopped and f"paste   -> {STALE}: {STALE_CHAIN}" in session.brain.turns[0]


@pytest.mark.parametrize("queued", ["wait", 'answer "noted"'])
def test_a_line_that_names_no_element_is_never_dropped_by_the_chain_check(queued: str) -> None:
    session = ChainSession(_screen())

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"key cmd+t\n{queued}"))

    assert session.ex.lines == ["key cmd+t"] and not report.stopped
    assert all(entry["status"] != STALE for entry in report.actions)


@pytest.mark.parametrize("cloud", [True, False])
def test_matching_titles_cannot_bind_queued_input(cloud: bool) -> None:
    before = replace(_screen(), binding=None, window="Document")
    session = ChainSession(replace(before))
    session.brain.cloud = cloud

    report = session.handle("edit", "en", first_snap=before, first_plan=parse("key cmd+a\npaste"))

    assert session.ex.lines == ["key cmd+a"]
    assert report.actions[-1]["status"] == STALE
    assert report.stopped == (not cloud)


@pytest.mark.parametrize("step, binding", [
    ("key cmd+a", DOCUMENT),
    ('open_url "https://example.com/next"', replace(DOCUMENT, page="next", url="https://example.com/next")),
])
def test_the_chain_continues_at_the_planned_destination(step: str, binding: Binding) -> None:
    session = ChainSession(replace(_screen(), binding=binding))

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"{step}\npaste\ndone"))

    assert report.finished
    assert session.ex.lines == [step, "paste"]


@pytest.mark.parametrize("document", ["first", "duplicate", None])
def test_only_the_original_tab_can_reuse_the_previous_button(document: str | None) -> None:
    activity = Activity()
    button = Element(4, "AXButton", "button", "Plus", frame=[1, 2, 10, 20], in_web=True)
    before = replace(_screen(), elements=[button], binding=DOCUMENT if document else None)
    after = replace(before, binding=replace(DOCUMENT, page=document) if document else None)
    activity.remember(Page(before, URL, 1), button)

    matches = activity.candidates(Page(after, URL, 1), Request(Target.PREVIOUS, frozenset()))

    assert matches == ([button] if document == "first" else [])


@pytest.mark.parametrize("language, command", [("en", "click same button"), ("es", "apretá mismo botón")])
def test_follow_up_phrases_keep_the_button_noun(language: str, command: str) -> None:
    request = phrases(language).request(tuple(fold(command).split()))

    assert request == Request(Target.PREVIOUS, frozenset())


def _drawing() -> Snapshot:
    surface = Element(1, "AXImage", "canvas", "drawing surface 600 wide 400 high", handle="surface",
                      frame=[0.0, 100.0, 600.0, 400.0], in_web=True)
    button = Element(2, "AXButton", "button", "Zoom", handle="zoom")

    return Snapshot({"pid": 3, "bundle_id": "test.board", "name": "Board"}, window="Board",
                    elements=[surface, button], binding=Binding("board"))


def test_a_point_on_the_same_surface_chains_after_its_own_stroke() -> None:
    assert can_chain_points(_drawing(), replace(_drawing(), texts=["Drawn"]), parse_line("press #1 10 10"))


@pytest.mark.parametrize("after", [
    replace(_drawing(), dialog="sheet", scope="sheet"),
    replace(_drawing(), context_menu=True),
    replace(_drawing(), elements=[replace(_drawing().elements[0], frame=[0.0, 120.0, 600.0, 400.0])]),
    replace(_drawing(), binding=Binding("other")),
    replace(_drawing(), window="Other"),
    replace(_drawing(), app={"pid": 4, "bundle_id": "test.board", "name": "Board"}),
])
def test_a_point_never_chains_across_an_unexpected_change(after: Snapshot) -> None:
    assert not can_chain_points(_drawing(), after, parse_line("press #1 10 10"))


def test_a_point_on_a_named_control_is_not_a_surface_point() -> None:
    assert not can_chain_points(_drawing(), _drawing(), parse_line("press #2 10 10"))


def test_the_repeat_guard_tells_two_points_and_two_shapes_apart() -> None:
    assert repeat_key(parse_line("press #1 10 10"), "canvas") != repeat_key(parse_line("press #1 20 10"), "canvas")
    assert repeat_key(parse_line("drag #1 10 10 30 30"), "canvas") != repeat_key(
        parse_line("drag #1 10 10 40 40"), "canvas")
    assert repeat_key(parse_line("draw circle #1"), "canvas") != repeat_key(parse_line("draw box #1"), "canvas")
    assert repeat_key(parse_line("press #1 10 10"), "canvas") == repeat_key(parse_line("press #1 10 10"), "canvas")


def test_an_unexpected_change_is_a_dialog_a_menu_or_another_window() -> None:
    assert unexpected_change(_drawing(), replace(_drawing(), dialog="sheet"))
    assert unexpected_change(_drawing(), replace(_drawing(), context_menu=True))
    assert unexpected_change(_drawing(), replace(_drawing(), window="Other"))
    assert unexpected_change(_drawing(), replace(_drawing(), binding=Binding("other")))
    assert not unexpected_change(_drawing(), replace(_drawing(), texts=["Drawn"]))


def test_different_strokes_on_one_surface_are_not_a_cycle() -> None:
    report = Report(lang="en", transcript="draw a house")
    progress = Progress(report, [], None)
    snapshot = _drawing()
    assert progress.observe(snapshot)

    for stroke in range(8):
        action = parse_line(f"drag #1 {stroke * 10} 10 {stroke * 10 + 20} 30")
        assert progress.can_run(action, snapshot)
        progress.applied(action, snapshot)
        assert progress.observe(snapshot)

    assert not report.repeated and not report.error


def test_the_same_stroke_with_no_effect_is_still_a_cycle() -> None:
    report = Report(lang="en", transcript="draw a house")
    progress = Progress(report, [], None)
    snapshot = _drawing()
    assert progress.observe(snapshot)

    for _ in range(MAX_REPEATS):
        action = parse_line("drag #1 10 10 30 30")
        progress.applied(action, snapshot)
        alive = progress.observe(snapshot)

    assert not alive and report.repeated == "drag #1 10 10 30 30" and report.error == STUCK
