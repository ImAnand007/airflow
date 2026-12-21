import pytest

from runtime.result import DONE, FAILED
from runtime.snapshot import Snapshot

from .mac import NOTES, Mac, control, field, perform, run_new, screen, skill

NEW_NOTE = {"key cmd+n": ('button "Share"',)}
WRITE = skill("key cmd+n", 'type "hello"', app=NOTES)
SWITCH, PRESS = 'checkbox "Wi-Fi"', 'press checkbox "Wi-Fi"'


def note(value: str, *others: str) -> Snapshot:
    return screen(field('textarea "Note"', value=value), *others, app=NOTES)


def playing(second: int, *controls: str) -> Snapshot:
    return screen('button "Stop"', *controls, texts=[f"0:{second:02}", "3:20"], window=f"Song 0:{second:02}")


def ticking(*controls: str) -> list[tuple[float, Snapshot]]:
    return [(0.4 * second, playing(second, *controls)) for second in range(1, 60)]


def settings(is_on: bool, *others: str) -> Snapshot:
    return screen(control(SWITCH, selected=is_on), *others)


def test_text_waits_for_a_slow_new_note_when_the_line_is_known_to_open_one():
    mac = Mac(note("old"))
    mac.on("key cmd+n", (2.0, note("", 'button "Share"')))

    outcome = perform(mac, 'run "new"', WRITE, effects=NEW_NOTE)

    assert outcome.result.ok
    assert mac.ran_at[1] >= 2.0


def test_text_is_not_typed_in_the_old_note_when_the_new_one_never_comes():
    mac = Mac(note("old"))

    outcome = perform(mac, 'run "new"', WRITE, effects=NEW_NOTE)

    assert (outcome.result.status, mac.ran, outcome.is_at_fault) == (FAILED, ["key cmd+n"], False)
    assert "the last step has not shown its effect" in outcome.result.detail


@pytest.mark.parametrize("front, effects", [
    (note("old"), {}), (note("", 'button "Share"'), NEW_NOTE)])
def test_text_does_not_wait_long_for_an_effect_that_is_not_known_or_is_there_already(front, effects):
    mac = Mac(front)

    assert perform(mac, 'run "new"', WRITE, effects=effects).result.ok
    assert mac.ran_at[1] < 0.8


def test_a_tick_of_a_clock_is_not_the_effect_of_a_step():
    mac = Mac(screen(field('textarea "Note"'), texts=["0:00"]))
    mac.on("key cmd+n", (0.1, screen(field('textarea "Note"'), texts=["0:01"])),
           (0.5, screen(field('textarea "Note"'), 'button "Share"', texts=["0:01"])))

    run_new(mac, "key cmd+n", 'type "hello"')

    assert mac.ran_at[1] >= 0.5


def test_a_slow_switch_is_turned_before_the_next_step_closes_its_window():
    mac = Mac(settings(False, 'button "Done"'))
    mac.on(PRESS, (1.5, settings(True, 'button "Done"')))
    mac.on('press button "Done"', (0.1, screen('button "Open"')))

    outcome = run_new(mac, PRESS, 'press button "Done"', expects=(f"{SWITCH} on", 'button "Open"'))

    assert outcome.is_verified
    assert mac.ran_at[1] >= 1.5


def test_a_switch_that_does_not_turn_is_not_applied():
    mac = Mac(settings(False, 'button "Apply"'))

    outcome = run_new(mac, PRESS, 'press button "Apply"', expects=(f"{SWITCH} on",))

    assert (outcome.result.status, mac.ran, outcome.is_at_fault) == (FAILED, [PRESS], True)


def test_a_player_that_ticks_does_not_hold_the_user_nor_hide_that_the_skill_is_wrong():
    mac = Mac(playing(0))
    mac.on('press button "Stop"', *ticking())

    outcome = run_new(mac, 'press button "Stop"', 'press button "Lyrics"')

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, True)
    assert mac.now < 5.0


@pytest.mark.parametrize("front", [
    screen(), screen('menu "File > New"'),
    screen('button "Other"', stats={"window": {"truncated": "time"}}),
    screen('button "Other"', stats={"menu": {"truncated": "nodes"}}),
    screen('button "Other"', stats={"window": {"error": "cannot complete"}}),
])
def test_a_control_missing_from_an_empty_or_partial_read_is_not_the_fault_of_the_skill(front):
    outcome = run_new(Mac(front), 'press button "New"')

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, False)


@pytest.mark.parametrize("page, is_at_fault", [((), False), ((control('button "Other"', in_web=True),), True)])
def test_a_page_that_is_still_blank_is_not_the_fault_of_the_skill(page, is_at_fault):
    front = screen('button "Reload"', *page)
    front.app["bundle_id"] = "com.apple.Safari"

    outcome = perform(Mac(front), 'run "new"', skill('press button "Report"', app="com.apple.Safari"))

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, is_at_fault)


def test_a_control_that_is_gone_because_its_work_is_done_already_is_not_the_fault_of_the_skill():
    outcome = run_new(Mac(screen('button "Pause"')), 'press button "Play"', expects=('button "Pause"',))

    assert (outcome.result.status, outcome.is_at_fault) == (FAILED, False)


@pytest.mark.parametrize("key", ["playpause", "mute"])
def test_a_media_key_that_flips_is_left_to_a_planner_that_knows_what_is_wanted(key):
    blind, seen = Mac(screen()), Mac(screen())

    assert not run_new(blind, f"key {key}").result.ok and blind.ran == []
    assert perform(seen, f"key {key}").result.status == DONE


def test_a_media_key_that_does_not_flip_runs_in_a_skill():
    assert run_new(Mac(screen()), "key next").result.ok


def test_a_done_item_that_leaves_the_list_still_counts_as_done():
    item, press = 'checkbox "Milk"', 'press checkbox "Milk"'
    mac = Mac(screen(control(item), 'button "Close"'))
    mac.on(press, (0.05, screen(control(item, selected=True), 'button "Close"')), (0.1, screen('button "Close"')))
    mac.on('press button "Close"', (0.1, screen('button "Open"')))

    outcome = run_new(mac, press, 'press button "Close"', expects=(f"{item} on", 'button "Open"'))

    assert outcome.is_verified
