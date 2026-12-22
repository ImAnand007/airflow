import pytest

from runtime.effects import Effect
from runtime.result import DONE, FAILED, Result
from runtime.snapshot import Snapshot

from .mac import FINDER, NOTES, Mac, control, field, perform, run_new, screen, skill

SHUFFLE, PRESS = 'checkbox "Shuffle"', 'press checkbox "Shuffle"'


def shuffle(is_on: bool, *others: str, **state) -> Snapshot:
    return screen(control(SHUFFLE, selected=is_on), *others, **state)


@pytest.mark.parametrize("goal, was_on", [("on", True), ("off", False)])
def test_a_control_that_already_has_the_wanted_state_is_not_pressed_and_the_skill_is_seen_to_work(goal, was_on):
    mac = Mac(shuffle(was_on))

    outcome = run_new(mac, PRESS, expects=(f"{SHUFFLE} {goal}",))

    assert (mac.ran, outcome.is_verified, outcome.result.verified) == ([], True, True)
    assert [(step.action.line(), step.state) for step in outcome.steps] == [(PRESS, goal)]
    assert mac.looks <= 2


def test_a_control_in_the_other_state_is_pressed_and_its_new_state_is_the_evidence():
    mac = Mac(shuffle(False))
    mac.on(PRESS, (0.3, shuffle(True)))

    outcome = run_new(mac, PRESS, expects=(f"{SHUFFLE} on",))

    assert (mac.ran, outcome.is_verified, outcome.steps[0].state) == ([PRESS], True, "on")


def test_a_state_that_does_not_come_is_a_failure_of_the_skill():
    outcome = run_new(Mac(shuffle(False)), PRESS, expects=(f"{SHUFFLE} on",))

    assert (outcome.result.status, outcome.is_verified, outcome.is_at_fault) == (FAILED, False, True)
    assert 'this was not seen: checkbox "Shuffle" on' in outcome.result.detail


@pytest.mark.parametrize("lines, expects", [((PRESS,), ()), ((PRESS, "key cmd+r", PRESS), (f"{SHUFFLE} on",)),
                                            (('key space on checkbox "Shuffle"',), ())])
def test_a_skill_that_does_not_tell_the_wanted_state_never_flips_a_control(lines, expects):
    mac = Mac(screen(control(SHUFFLE, selected=True, focused=True)))

    outcome = run_new(mac, *lines, expects=expects)

    assert (outcome.result.status, mac.ran, outcome.is_at_fault) == (FAILED, [], False)
    assert "which one is wanted is not known" in outcome.result.detail


def test_a_tab_only_turns_on_so_it_is_pressed_without_a_known_state():
    mac = Mac(screen(control('tab "General"')))

    assert run_new(mac, 'press tab "General"').result.ok
    assert mac.ran == ['press tab "General"']


def test_a_planner_that_sees_the_screen_may_flip_a_control():
    mac = Mac(shuffle(True))

    assert perform(mac, PRESS).result.ok and mac.ran == [PRESS]


def test_a_state_left_in_a_dialog_that_closed_since_still_counts():
    mac = Mac(shuffle(False, 'button "OK"', dialog="sheet"))
    mac.on(PRESS, (0.1, shuffle(True, 'button "OK"', dialog="sheet")))
    mac.on('press button "OK"', (0.1, screen('button "Play"')))

    outcome = run_new(mac, PRESS, 'press button "OK"', expects=('button "Play"', f"{SHUFFLE} on"))

    assert outcome.is_verified


def test_a_state_from_an_earlier_step_does_not_show_that_the_last_one_worked():
    mac = Mac(shuffle(False, 'button "OK"'))
    mac.on(PRESS, (0.1, shuffle(True, 'button "OK"')))

    outcome = run_new(mac, PRESS, 'press button "OK"', expects=(f"{SHUFFLE} on",))

    assert outcome.result.ok and not outcome.is_verified


def test_controls_that_came_with_another_value_may_be_missing_and_then_nothing_is_verified():
    mac = Mac(screen('button "Search"'))
    mac.on('press button "Search"', (0.1, screen('button "Filters"')))

    outcome = run_new(mac, 'press button "Search"',
                      expects=('button "Filters"', 'button "More for Yellow"', 'button "More for Clocks"'))

    assert (outcome.result.status, outcome.is_verified, outcome.is_at_fault) == (DONE, False, False)


def test_once_enough_is_shown_the_rest_is_waited_for_only_while_the_screen_moves():
    mac = Mac(screen('button "New"', 'button "Share"'))

    outcome = run_new(mac, 'press button "New"', expects=('button "Share"', 'button "Undo"'))

    assert outcome.result.ok and not outcome.is_verified
    assert mac.now < 0.8


@pytest.mark.parametrize("line, front, effect", [
    ('press button "Mute"', screen('button "Mute"'), Effect.VERIFIED), ('open_app "finder"', screen(), None)])
def test_a_line_with_nothing_left_to_wait_for_takes_one_more_read(line, front, effect):
    mac = Mac(front)
    mac.answers[line] = [Result(DONE, line, effect=effect)]

    assert perform(mac, line).result.ok
    assert mac.looks == 2


def test_an_app_that_is_still_coming_is_waited_for():
    mac = Mac(screen(app=NOTES))
    mac.on('open_app "Finder"', (0.3, screen('button "New"')))

    assert perform(mac, 'open_app "Finder"').steps[0].app == FINDER


def loading(until: float, *last: str) -> list[tuple[float, Snapshot]]:
    count = int(until / 0.5)

    return [(0.5 * number, screen(texts=[f"{number}"])) for number in range(1, count)] + [(until, screen(*last))]


def test_a_step_waits_longer_while_the_screen_keeps_changing():
    mac = Mac(screen('button "Go"'))
    mac.on('press button "Go"', *loading(6.0, 'button "Report"'))

    assert run_new(mac, 'press button "Go"', 'press button "Report"').result.ok


def test_a_screen_that_never_holds_still_ends_the_wait_and_is_not_the_fault_of_the_skill():
    mac = Mac(screen('button "Go"'))
    mac.on('press button "Go"', *loading(30.0))

    outcome = run_new(mac, 'press button "Go"', 'press button "Report"')

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, False)
    assert 10.0 <= mac.now < 11.5


def test_evidence_that_takes_long_is_waited_for_while_the_screen_changes():
    mac = Mac(screen('button "Go"'))
    mac.on('press button "Go"', *loading(6.0, 'row "Trips"'))

    outcome = perform(mac, 'run "new" "Trips"',
                      skill('press button "Go"', parameters=("name",), expects=('row "{name}"',)))

    assert outcome.is_verified


@pytest.mark.parametrize("lines, front, is_at_fault", [
    (('press button "New"',), screen('button "Other"'), True),
    (('press button "New"',), screen('button "Other"', dialog="sheet"), False),
    (('press button "New"',), screen('button "Other"', context_menu=True), False),
    (('press button "New"',), screen('button "New"', 'button "New"'), False),
    (('press button "Send"',), screen('button "Send"'), False),
    (('type "hello"',), screen('button "New"'), False),
])
def test_only_a_control_that_its_own_app_does_not_have_is_the_fault_of_the_skill(lines, front, is_at_fault):
    outcome = run_new(Mac(front), *lines)

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, is_at_fault)


@pytest.mark.parametrize("before, is_at_fault", [(('button "New"', 'button "Path"'), True), (('button "New"',), False)])
def test_what_was_there_from_the_start_does_not_excuse_a_step_that_never_finds_its_control(before, is_at_fault):
    mac = Mac(screen(*before))
    mac.on('press button "New"', (0.1, screen('button "New"', 'button "Path"', 'row "Trips"')))

    outcome = run_new(mac, 'press button "New"', 'press button "OK"', expects=('button "Path"',))

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, is_at_fault)


def test_a_skill_that_finds_its_place_already_open_is_not_wrong():
    mac = Mac(screen('button "Back"', 'button "Show"'))

    outcome = run_new(mac, "key cmd+,", 'press button "Privacy"', expects=('button "Back"', 'button "Show"'))

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, False)


def test_a_missing_control_that_the_caller_named_is_not_the_fault_of_the_skill():
    outcome = perform(Mac(screen('row "Ana"')), 'run "new" "Bob"', skill('open row "{who}"', parameters=("who",)))

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, False)


def test_a_wrong_call_another_app_or_a_stop_is_not_the_fault_of_the_skill():
    behind, stopped = Mac(screen(app=NOTES)), Mac(screen())
    stopped.stop_at = 0.5
    outcomes = [perform(Mac(screen()), 'run "new" "a"', skill("key cmd+n")), perform(Mac(screen()), 'run "unknown"'),
                run_new(behind, 'press button "New"'), run_new(stopped, 'press button "New"')]

    assert not any(outcome.result.ok or outcome.is_at_fault for outcome in outcomes)


def test_a_required_value_that_is_not_seen_is_the_fault_of_the_skill_unless_a_dialog_covers_it():
    faults = []
    for dialog in ("", "sheet"):
        mac = Mac(screen('button "New"'))
        mac.on('press button "New"', (0.1, screen('button "Other"', dialog=dialog)))
        faults.append(perform(mac, 'run "new" "Trips"', skill('press button "New"', parameters=("name",),
                                                              expects=('row "{name}"',))).is_at_fault)

    assert faults == [True, False]


@pytest.mark.parametrize("front, forbidden", [(NOTES, "open_app"), (FINDER, "key"), (NOTES, "key")])
def test_a_skill_with_one_step_that_is_not_allowed_runs_nothing(front, forbidden):
    mac = Mac(screen('button "New"', app=front))
    mac.forbidden = frozenset((forbidden,))

    outcome = run_new(mac, 'press button "New"', "key cmd+s")

    assert (outcome.result.status, outcome.is_at_fault, mac.ran) == (FAILED, False, [])


def test_a_skill_in_the_app_in_front_does_not_need_leave_to_open_it():
    mac = Mac(screen('button "New"'))
    mac.forbidden = frozenset(("open_app",))

    assert run_new(mac, 'press button "New"').result.ok


def test_a_key_that_ends_an_unnamed_field_waits_for_a_field_with_the_keyboard():
    mac = Mac(screen(field('textarea "Note"')))
    mac.on("key cmd+r", (0.2, screen('row "One"')), (1.0, screen(field('textfield "Name"'))))

    run_new(mac, "key cmd+r", "key enter")

    assert mac.ran == ["key cmd+r", "key enter"]
    assert mac.ran_at[1] >= 1.0
