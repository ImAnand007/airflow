from __future__ import annotations

from dataclasses import replace

import pytest

from benchmark.background.schema import AppSighting
from benchmark.background.spec import BackgroundSpec
from benchmark.sandbox_tasks import (ARTICLE, BROWSER_APP, CROSS_USER, FOREGROUND_CHANGED, INCOMPLETE,
                                     JOURNEY_ACTIONS, OUT_OF_SCOPE, UNINTENDED, UNKNOWN, VirtualWindow,
                                     parse_action_line, run_sandbox_task, search_read_paste_task,
                                     two_window_desktop)


def _extra_window(identifier: str, owner: str, pid: int, text: str = "") -> VirtualWindow:
    app = AppSighting(pid, "com.example.notes")
    return VirtualWindow(identifier, app, owner, "note", identifier.title(), text=text)


def test_the_two_window_journey_searches_reads_and_pastes_in_the_background():
    desktop = two_window_desktop()
    task = search_read_paste_task()

    result = run_sandbox_task(task, desktop, JOURNEY_ACTIONS)

    assert result.ok and result.violations == ()
    assert result.final.window("browser").query == "Grace Hopper"
    assert result.final.window("browser").title == ARTICLE.title
    assert result.final.window("browser").text == ARTICLE.text
    assert result.final.window("notes").text == ARTICLE.text
    assert result.final.clipboard == ARTICLE.text
    assert result.final.foreground == desktop.foreground
    assert result.verdict.clean and result.verdict.samples_taken == len(JOURNEY_ACTIONS) + 2


def test_the_same_actions_always_leave_the_same_virtual_state():
    first = run_sandbox_task(search_read_paste_task(), two_window_desktop(), JOURNEY_ACTIONS)
    second = run_sandbox_task(search_read_paste_task(), two_window_desktop(), JOURNEY_ACTIONS)

    assert first.final == second.final and first.violations == second.violations


def test_a_journey_without_the_paste_into_the_note_is_incomplete():
    result = run_sandbox_task(search_read_paste_task(), two_window_desktop(), JOURNEY_ACTIONS[:-1])

    assert not result.ok and [violation.kind for violation in result.violations] == [INCOMPLETE]
    assert "notes.text" in result.reason


def test_searching_for_an_absent_page_leaves_the_journey_incomplete():
    actions = ('search "browser" "Unknown"', 'read "browser" "Unknown"', 'copy "browser"', 'paste "notes"')

    result = run_sandbox_task(search_read_paste_task(), two_window_desktop(), actions)

    assert not result.ok and {violation.kind for violation in result.violations} == {INCOMPLETE}
    assert result.final.window("notes").text == ""


def test_an_activation_changes_the_foreground_and_fails_the_sandbox():
    actions = JOURNEY_ACTIONS + ('activate "browser"',)

    result = run_sandbox_task(search_read_paste_task(), two_window_desktop(), actions)

    assert not result.ok and [violation.kind for violation in result.violations] == [FOREGROUND_CHANGED]
    assert result.final.foreground == BROWSER_APP and not result.verdict.clean


def test_a_cross_user_action_is_refused_without_touching_the_other_users_window():
    desktop = two_window_desktop()
    other = _extra_window("bob-notes", "bob", 400, text="private")
    desktop = replace(desktop, windows=(*desktop.windows, other))

    result = run_sandbox_task(search_read_paste_task(), desktop, JOURNEY_ACTIONS + ('paste "bob-notes"',))

    assert [violation.kind for violation in result.violations] == [CROSS_USER]
    assert result.final.window("bob-notes").text == "private"


def test_an_action_outside_the_task_scope_is_refused():
    desktop = two_window_desktop()
    scratch = _extra_window("scratch", "alice", 500, text="draft")
    desktop = replace(desktop, windows=(*desktop.windows, scratch))

    result = run_sandbox_task(search_read_paste_task(), desktop, JOURNEY_ACTIONS + ('paste "scratch"',))

    assert [violation.kind for violation in result.violations] == [OUT_OF_SCOPE]
    assert result.final.window("scratch").text == "draft"


def test_an_extra_change_inside_scope_is_reported_as_unintended():
    desktop = two_window_desktop()
    scratch = _extra_window("scratch", "alice", 500, text="draft")
    desktop = replace(desktop, windows=(*desktop.windows, scratch))
    task = replace(search_read_paste_task(), scope=frozenset({"browser", "notes", "scratch"}))

    result = run_sandbox_task(task, desktop, JOURNEY_ACTIONS + ('paste "scratch"',))

    assert [violation.kind for violation in result.violations] == [UNINTENDED]
    assert result.final.window("scratch").text == "draft" + ARTICLE.text


def test_searching_a_note_window_is_an_unintended_action():
    result = run_sandbox_task(search_read_paste_task(), two_window_desktop(),
                              JOURNEY_ACTIONS + ('search "notes" "Grace Hopper"',))

    assert [violation.kind for violation in result.violations] == [UNINTENDED]
    assert result.final.window("notes").query == ""


def test_a_task_that_needs_the_front_is_explicitly_rejected():
    task = replace(search_read_paste_task(),
                   background=BackgroundSpec(BROWSER_APP.bundle_id, needs_front=True))

    with pytest.raises(ValueError, match="needs_front=True is unsupported"):
        run_sandbox_task(task, two_window_desktop(), JOURNEY_ACTIONS)


@pytest.mark.parametrize(("line", "text", "has_text_argument"), [
    ('paste "notes"', "", False),
    ('paste "notes" ""', "", True),
    ('read "browser" "Grace Hopper"', "Grace Hopper", True),
])
def test_parsing_action_lines_preserves_whether_a_text_argument_is_present(line, text, has_text_argument):
    action = parse_action_line(line)

    assert (action.text, action.has_text_argument) == (text, has_text_argument)


@pytest.mark.parametrize("line", [
    'delete "browser"',
    'paste "missing"',
    'read "browser"',
    'read "browser" "Grace" "Hopper"',
    'paste "notes',
    'copy "browser" "extra"',
    'copy "browser" ""',
    'read "browser" ""',
    'paste "notes" ""',
])
def test_unknown_or_malformed_actions_are_refused(line):
    result = run_sandbox_task(search_read_paste_task(), two_window_desktop(), JOURNEY_ACTIONS + (line,))

    assert [violation.kind for violation in result.violations] == [UNKNOWN]
    assert result.final == run_sandbox_task(search_read_paste_task(), two_window_desktop(), JOURNEY_ACTIONS).final
