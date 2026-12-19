from dataclasses import replace

import pytest

from runtime.actions import Action, parse
from runtime.activity import Activity, Page
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, STALE, Result
from runtime.lang import fold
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

    def plan(self, language: str, transcript: str, snapshot: Snapshot, history: list[str]) -> list[Action]:
        """Reject replanning on an unexpected destination."""
        raise AssertionError("The original reply should be the only plan")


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
def test_unexpected_changes_stop_the_chain(after: Snapshot, queued: str) -> None:
    session = ChainSession(after)

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"key cmd+a\n{queued}"))

    assert session.ex.lines == ["key cmd+a"]
    assert report.stopped and report.actions[-1]["status"] == STALE


@pytest.mark.parametrize("queued", ['type "draft"', "key return", "paste"])
def test_new_window_with_unexpected_focus_blocks_queued_input(queued: str) -> None:
    """A new window in the requested app cannot establish the intended field."""
    before = replace(_screen(), scope="", binding=Binding("original"))
    after = replace(_screen("second"), scope="", window="New Note", binding=Binding("new"))
    session = ChainSession(after)

    report = session.handle("edit", "en", first_snap=before, first_plan=parse(f"key cmd+n\n{queued}"))

    assert session.ex.lines == ["key cmd+n"]
    assert report.stopped and report.actions[-1]["status"] == STALE
    assert report.actions[-1]["line"] == queued


@pytest.mark.parametrize("focus", ["first", "second", "third"])
def test_pressing_a_field_only_allows_paste_into_that_field(focus: str) -> None:
    session = ChainSession(_screen(focus))

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse("press #2\npaste\ndone"))

    assert report.finished == (focus == "second")
    assert session.ex.lines == (["press #2", "paste"] if focus == "second" else ["press #2"])


@pytest.mark.parametrize("name", ["Notes", "Other"])
def test_opening_an_app_only_allows_input_in_the_requested_app(name: str) -> None:
    after = Snapshot({"pid": 2, "name": name, "bundle_id": f"test.{name}"}, binding=Binding("new"))
    session = ChainSession(after)
    launch = 'open_app "Notes"'

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"{launch}\nkey cmd+n\ndone"))

    assert report.finished == (name == "Notes")
    assert session.ex.lines == ([launch, "key cmd+n"] if name == "Notes" else [launch])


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
def test_unverified_transitions_stop_before_paste(step: str, after: Snapshot) -> None:
    session = ChainSession(after)

    report = session.handle("edit", "en", first_snap=_screen(), first_plan=parse(f"{step}\npaste"))

    assert session.ex.lines == [step]
    assert report.stopped and report.actions[-1]["status"] == STALE


@pytest.mark.parametrize("cloud", [True, False])
def test_matching_titles_cannot_bind_queued_input(cloud: bool) -> None:
    before = replace(_screen(), binding=None, window="Document")
    session = ChainSession(replace(before))
    session.brain.cloud = cloud

    report = session.handle("edit", "en", first_snap=before, first_plan=parse("key cmd+a\npaste"))

    assert session.ex.lines == ["key cmd+a"]
    assert report.stopped and report.actions[-1]["status"] == STALE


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
