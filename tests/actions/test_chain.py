from dataclasses import replace

import pytest

from runtime.actions import parse_line
from runtime.activity import Activity, Page
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.chain import can_chain_points, follows, repeat_key
from runtime.lang import fold
from runtime.longtask import MAX_REPEATS
from runtime.progress.tracker import STUCK, Progress
from runtime.routing import Request, Target, phrases
from runtime.session import Report


URL = "https://example.com/game"
DOCUMENT = Binding("window", (1,), "first", URL)
BROWSER = "/Applications/Safari.app"
MAIL = "/Applications/Mail.app"


def _screen(focus: str = "first") -> Snapshot:
    fields = [
        Element(number, "AXTextField", "textfield", "Text", handle=name, focused=name == focus)
        for number, name in enumerate(("first", "second", "third"), 1)
    ]

    return Snapshot({"pid": 1, "bundle_id": "test.editor", "name": "Editor"}, elements=fields,
                    binding=DOCUMENT, scope="sheet")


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


def test_a_point_chains_on_a_page_that_counts_in_its_own_title() -> None:
    page = replace(_drawing(), binding=Binding("board", (0,), "page", "https://example.org/"))

    assert can_chain_points(page, replace(page, window="(1) Board"), parse_line("press #1 10 10"))
    assert not can_chain_points(page, replace(page, window="Other", binding=Binding("board")), parse_line("press #1 10 10"))


def test_a_point_on_a_named_control_is_not_a_surface_point() -> None:
    assert not can_chain_points(_drawing(), _drawing(), parse_line("press #2 10 10"))


def test_the_repeat_guard_tells_two_points_and_two_shapes_apart() -> None:
    assert repeat_key(parse_line("press #1 10 10"), "canvas") != repeat_key(parse_line("press #1 20 10"), "canvas")
    assert repeat_key(parse_line("drag #1 10 10 30 30"), "canvas") != repeat_key(
        parse_line("drag #1 10 10 40 40"), "canvas")
    assert repeat_key(parse_line("draw circle #1"), "canvas") != repeat_key(parse_line("draw box #1"), "canvas")
    assert repeat_key(parse_line("press #1 10 10"), "canvas") == repeat_key(parse_line("press #1 10 10"), "canvas")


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


def test_the_line_after_open_app_runs_by_bundle_path_not_by_display_name() -> None:
    fresh = Snapshot({"pid": 5, "name": "Notas", "bundle_id": "com.apple.Notes",
                      "path": "/System/Applications/Notes.app"})

    assert follows(_screen(), fresh, parse_line('open_app "Notes"'), opened="/System/Applications/Notes.app")


def test_the_line_after_open_app_is_dropped_when_another_app_is_in_front() -> None:
    fresh = Snapshot({"pid": 5, "name": "Notas", "bundle_id": "com.apple.Notes",
                      "path": "/System/Applications/Notes.app"})

    assert not follows(_screen(), fresh, parse_line('open_app "Notes"'), opened="/Applications/Mail.app")


def _browser(url: str = URL) -> Snapshot:
    return Snapshot({"pid": 5, "bundle_id": "com.apple.Safari", "name": "Safari", "path": BROWSER},
                    binding=Binding("tab", url=url))


def test_the_line_after_open_url_runs_in_the_browser_that_was_opened() -> None:
    fresh = _browser("https://www.example.com/story/")

    assert follows(_screen(), fresh, parse_line('open_url "https://example.com/story"'), opened=BROWSER)


def test_the_line_after_open_url_is_dropped_when_another_app_is_in_front() -> None:
    fresh = Snapshot({"pid": 6, "bundle_id": "com.apple.mail", "name": "Mail", "path": MAIL})

    assert not follows(_screen(), fresh, parse_line('open_url "https://example.com/story"'), opened=BROWSER)


@pytest.mark.parametrize("verb", ["tab new", "tab close", "tab next", "tab previous", "back", "forward"])
def test_the_line_after_a_tab_or_a_page_change_runs_whatever_the_page_shows(verb: str) -> None:
    assert follows(_browser(), _browser("https://elsewhere.test/other"), parse_line(verb))


@pytest.mark.parametrize("verb", ["tab new", "tab close", "tab next", "tab previous", "back", "forward"])
def test_the_line_after_a_tab_or_a_page_change_is_dropped_when_another_app_is_in_front(verb: str) -> None:
    other = Snapshot({"pid": 6, "bundle_id": "com.apple.mail", "name": "Mail", "path": MAIL})

    assert not follows(_browser(), other, parse_line(verb))


@pytest.mark.parametrize("verb", ["tab new", "tab close", "tab next", "tab previous", "back", "forward"])
def test_a_recorded_opened_app_never_authorizes_a_tab_line_in_another_app(verb: str) -> None:
    other = Snapshot({"pid": 6, "bundle_id": "com.apple.mail", "name": "Mail", "path": MAIL})

    assert not follows(_browser(), other, parse_line(verb), opened=MAIL)


def test_the_line_after_open_url_is_dropped_when_the_page_is_on_another_site() -> None:
    fresh = _browser("https://elsewhere.test/other")

    assert not follows(_browser(), fresh, parse_line('open_url "https://example.com/story"'), opened=BROWSER)


def test_the_line_after_open_url_runs_when_a_new_tab_is_in_front_on_the_requested_site() -> None:
    fresh = _browser("https://www.example.com/story/")

    assert follows(_browser(), fresh, parse_line('open_url "https://example.com/story" tab'),
                   opened=BROWSER, new_tab=True)


def test_the_line_after_open_url_is_dropped_when_a_new_tab_never_replaced_the_page() -> None:
    assert not follows(_browser(), _browser(), parse_line('open_url "https://example.com/story" tab'),
                       opened=BROWSER, new_tab=True)


def test_the_line_after_open_url_is_dropped_when_the_new_tab_is_on_another_site() -> None:
    fresh = _browser("https://elsewhere.test/other")

    assert not follows(_browser(), fresh, parse_line('open_url "https://example.com/story" tab'),
                       opened=BROWSER, new_tab=True)


@pytest.mark.parametrize("next_line", ["wait", 'answer "listo"', "done"])
def test_a_trailing_line_that_acts_on_nothing_is_never_dropped_by_the_destination_check(next_line: str) -> None:
    other = Snapshot({"pid": 6, "bundle_id": "com.apple.mail", "name": "Mail", "path": MAIL})
    opened_url = parse_line('open_url "https://example.com/story"')

    assert follows(_screen(), other, opened_url, next_action=parse_line(next_line), opened=BROWSER)


def test_a_trailing_line_that_acts_is_still_dropped_by_the_destination_check() -> None:
    other = Snapshot({"pid": 6, "bundle_id": "com.apple.mail", "name": "Mail", "path": MAIL})
    opened_url = parse_line('open_url "https://example.com/story"')

    assert not follows(_screen(), other, opened_url, next_action=parse_line('copy "1815"'), opened=BROWSER)
