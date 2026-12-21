import pytest

from runtime.actions import Action, parse_line
from runtime.effects import Effect
from runtime.result import DONE, FAILED, REFUSED, STALE, STOPPED, Result
from runtime.snapshot import Element, Snapshot
from runtime.world.perform import Performer
from runtime.world.schema import App, Outcome, Skill, World

FINDER, NOTES = "com.apple.finder", "com.apple.Notes"
APPS = {FINDER: App(FINDER, "Finder"), NOTES: App(NOTES, "Notes")}
ROLES = {"button": "AXButton", "textfield": "AXTextField", "textarea": "AXTextArea", "row": "AXRow",
         "menu": "AXMenuItem"}


def control(described: str, **state) -> Element:
    named = parse_line(f"press {described}")
    return Element(0, ROLES[named.kind], named.kind, named.label, handle=described, **state)


def screen(*controls: str | Element, app: str = FINDER, **state) -> Snapshot:
    elements = [control(one) if isinstance(one, str) else one for one in controls]
    for number, element in enumerate(elements, 1):
        element.id = number

    return Snapshot({"name": APPS[app].name, "bundle_id": app, "pid": len(app)}, elements=elements, **state)


def field(described: str, **state) -> Element:
    return control(described, focused=True, **state)


class Mac:
    def __init__(self, first: Snapshot) -> None:
        self.now = 0.0
        self.shown = first
        self.coming: list[tuple[float, Snapshot]] = []
        self.effects: dict[str, list[tuple[float, Snapshot]]] = {}
        self.answers: dict[str, list[Result]] = {}
        self.ran: list[str] = []
        self.ran_at: list[float] = []
        self.stop_at: float | None = None

    def on(self, line: str, *screens: tuple[float, Snapshot]) -> None:
        self.effects[line] = list(screens)

    def look(self) -> Snapshot:
        self.now += 0.01
        while self.coming and self.coming[0][0] <= self.now:
            self.shown = self.coming.pop(0)[1]
        return self.shown

    def pump(self, seconds: float) -> None:
        self.now += seconds

    def stopped(self) -> bool:
        return self.stop_at is not None and self.now >= self.stop_at

    def run(self, action: Action, snap: Snapshot | None, lang_code: str) -> Result:
        assert snap is None or snap is self.shown
        element = snap.get(action.target) if snap is not None and action.target is not None else None
        line = action.line() if element is None else action.line().replace(f"#{action.target}", str(element.handle))
        answers = self.answers.get(line)
        result = answers.pop(0) if answers else Result(DONE, line, target_app="/Applications/Front.app")
        if result.ok:
            self.ran.append(line)
            self.ran_at.append(self.now)
            self.coming = [(self.now + delay, shown) for delay, shown in self.effects.get(line, [])]
        return result


def perform(mac: Mac, line: str, *skills: Skill) -> Outcome:
    world = World(APPS, {skill.name: skill for skill in skills})
    return Performer(mac, mac.look, mac.pump, lambda: mac.now, mac.stopped).perform(parse_line(line), world, "en")


def skill(*lines: str, name: str = "new", app: str = FINDER, **fields) -> Skill:
    return Skill(name, app, tuple(parse_line(line) for line in lines), **fields)


def run_new(mac: Mac, *lines: str, **fields) -> Outcome:
    return perform(mac, 'run "new"', skill(*lines, **fields))


def finder_that_creates_trips() -> Mac:
    mac = Mac(screen('button "New"', app=NOTES))
    mac.on('open_app "Finder"', (0.0, screen('button "New"')))
    mac.on('press button "New"', (0.4, screen(field('textfield "Name"'), 'button "Create"', dialog="sheet")))
    mac.on('type textfield "Name" "Trips"', (0.02, screen(field('textfield "Name"', value="Trips"), 'button "Create"')))
    mac.on('press button "Create"', (0.6, screen('button "New"', 'button "Share"', 'row "Trips"')))
    return mac


CREATE_FOLDER = skill('press button "New"', 'type textfield "Name" "{name}"', 'press button "Create"',
                      parameters=("name",), expects=('button "Share"', 'row "{name}"'))


def test_a_skill_opens_its_app_runs_every_step_with_the_given_value_and_is_seen_to_work():
    mac = finder_that_creates_trips()

    outcome = perform(mac, 'run "new" "Trips"', CREATE_FOLDER)

    assert mac.ran == ['open_app "Finder"', *(step.action.line() for step in outcome.steps)]
    assert [step.appeared for step in outcome.steps] == [
        ('textfield "Name"', 'button "Create"'), (), ('button "New"', 'button "Share"', 'row "Trips"')]
    assert {(step.app, step.app_name) for step in outcome.steps} == {(FINDER, "Finder")}
    assert outcome.is_verified and outcome.result.verified
    assert (outcome.result.action, outcome.result.target_app) == ('run "new" "Trips"', "/Applications/Front.app")
    assert mac.now < 1.5


@pytest.mark.parametrize("line, record", [('run "unknown"', {}), ('run "new"', {}), ('run "new" "a" "b"', {}),
                                          ('run "new" "a"', {"wins": 1, "losses": 2})])
def test_a_skill_that_cannot_run_as_asked_runs_nothing(line, record):
    mac = Mac(screen('button "New"'))

    outcome = perform(mac, line, skill('press button "New"', parameters=("name",), **record))
    assert (outcome.result.status, outcome.steps, mac.ran) == (FAILED, (), [])


def test_a_value_that_looks_like_a_placeholder_is_only_text():
    mac = Mac(screen(field('textfield "To"')))

    perform(mac, 'run "new" "{b}" "x"', skill('type textfield "To" "{a} {b}"', parameters=("a", "b")))

    assert mac.ran == ['type textfield "To" "{b} x"']


def test_nothing_is_pressed_while_another_app_is_in_front():
    closed, behind, left = (Mac(screen('button "New"', app=app)) for app in (NOTES, NOTES, FINDER))
    closed.answers['open_app "Finder"'] = [Result(FAILED, "", "another app is in front of Finder")]
    left.on('press button "New"', (0.1, screen('button "Create"', app=NOTES)))

    outcomes = [run_new(mac, 'press button "New"', 'press button "Create"') for mac in (closed, behind, left)]

    assert [mac.ran for mac in (closed, behind, left)] == [[], ['open_app "Finder"'], ['press button "New"']]
    assert all("another app is in front" in outcome.result.detail for outcome in outcomes)
    assert outcomes[-1].steps[0].appeared == ()


@pytest.mark.parametrize("line, front, reason", [
    ('press button "New"', screen('button "Other"'), "not on the screen"),
    ('press button "New"', screen('button "New"', 'button "New"'), "repeated"),
    ('press button "Send"', screen('button "Send"'), "send"),
    ("key cmd+delete", screen('row "Trips"'), "delete"),
    ("key cmd+n", screen(field('textfield "Save as"'), dialog="sheet"), "a dialog or a menu is open"),
    ('key enter on textfield "Find"', screen(field('textarea "Note"'), 'textfield "Find"'), "without the keyboard"),
    ('type "hello"', screen('textfield "Name"'), "no editable field has the keyboard"),
])
def test_a_first_step_that_is_unsafe_or_a_guess_is_a_quick_miss_with_nothing_run(line, front, reason):
    mac = Mac(front)

    outcome = run_new(mac, line)

    assert (outcome.result.status, outcome.steps, mac.ran) == (FAILED, (), [])
    assert reason in outcome.result.detail and "Already ran: nothing" in outcome.result.detail
    assert mac.now < 1.2


def test_an_unexpected_sheet_stops_the_skill_and_the_account_does_not_quote_it():
    mac = Mac(screen('button "New"'))
    mac.on('press button "New"', (0.1, screen('button "Do not save"', dialog="sheet")))

    outcome = run_new(mac, 'press button "New"', 'press button "Create"')

    assert (outcome.result.status, mac.ran) == (FAILED, ['press button "New"'])
    assert outcome.result.detail == ('step 2 of 2, press button "Create": its control is not on the screen; '
                                     'a sheet is open. Already ran: press button "New"')


def test_a_planner_may_still_dismiss_a_dialog_with_a_key():
    assert perform(Mac(screen('button "Cancel"', dialog="sheet")), "key escape").result.ok


@pytest.mark.parametrize("line, ran, early, late", [
    ('press button "Create"', 'press button "Create"', screen(), screen('button "Create"')),
    ('press button "Create"', 'press button "Create"', screen(control('button "Create"', enabled=False)),
     screen('button "Create"')),
    ('key enter on textfield "Find"', "key enter", screen(field('textarea "Note"'), 'textfield "Find"'),
     screen('textarea "Note"', field('textfield "Find"'))),
])
def test_a_step_waits_for_its_control_to_appear_to_be_enabled_or_to_take_the_keyboard(line, ran, early, late):
    mac = Mac(screen('button "New"'))
    mac.on('press button "New"', (0.1, early), (2.0, late))

    run_new(mac, 'press button "New"', line)

    assert mac.ran == ['press button "New"', ran]
    assert mac.ran_at[1] >= 2.0


def test_text_waits_for_the_new_note_instead_of_landing_in_the_old_one():
    mac = Mac(screen(field('textarea "Note"', value="old"), app=NOTES))
    mac.on("key cmd+n", (0.3, screen(field('textarea "Note"'), 'row "New note"', app=NOTES)))

    run_new(mac, "key cmd+n", 'type "hello"', app=NOTES)

    assert mac.ran == ["key cmd+n", 'type "hello"']
    assert mac.ran_at[1] >= 0.3


def test_a_step_the_executor_checked_itself_does_not_wait_for_the_screen_to_settle():
    line = 'type textfield "Name" "Ana"'
    mac = Mac(screen(field('textfield "Name"'), 'button "Save"'))
    mac.answers[line] = [Result(DONE, line, effect=Effect.VERIFIED)]

    run_new(mac, line, 'press button "Save"')

    assert mac.ran_at[1] - mac.ran_at[0] < 0.05


@pytest.mark.parametrize("stop_at, lines, ran", [
    (0.0, ['press button "New"'], []),
    (0.2, ["key cmd+n", "key cmd+b"], ["key cmd+n"]),
    (1.0, ['press button "New"', 'press button "Create"'], ['press button "New"']),
])
def test_a_stop_ends_any_wait_at_once_and_keeps_what_ran(stop_at, lines, ran):
    mac = Mac(screen('button "New"'))
    mac.stop_at = stop_at

    outcome = run_new(mac, *lines)

    assert (outcome.result.status, mac.ran) == (STOPPED, ran)
    assert [step.action.line() for step in outcome.steps] == ran
    assert mac.now < stop_at + 0.1


@pytest.mark.parametrize("answers, risk, status, ran", [
    ([STALE], None, DONE, ['press button "New"']), ([STALE] * 99, None, FAILED, []),
    ([STALE], "credentials", FAILED, []), ([FAILED], None, FAILED, []), ([REFUSED], None, REFUSED, []),
    ([STOPPED], None, STOPPED, [])])
def test_only_a_stale_step_without_a_risk_is_taken_again_and_not_for_ever(answers, risk, status, ran):
    mac = Mac(screen('button "New"'))
    mac.answers['press button "New"'] = [Result(answer, "", risk=risk) for answer in answers]

    outcome = run_new(mac, 'press button "New"')

    assert (outcome.result.status, mac.ran, len(outcome.steps)) == (status, ran, len(ran))
    assert (answers[-1] in outcome.result.detail) == (status != DONE)


def test_a_skill_whose_result_does_not_come_fails_and_says_what_was_missing():
    mac = finder_that_creates_trips()
    mac.on('press button "Create"', (0.1, screen('button "New"', 'button "Share"')))

    outcome = perform(mac, 'run "new" "Trips"', CREATE_FOLDER)

    assert (outcome.result.status, len(outcome.steps)) == (FAILED, 3)
    assert 'every step ran, but this was not seen: row "Trips"' in outcome.result.detail


def test_half_of_what_is_expected_is_enough_when_it_is_new():
    mac = Mac(screen('button "New"'))
    mac.on('press button "New"', (0.1, screen('button "Done"')))

    outcome = run_new(mac, 'press button "New"', expects=('button "Done"', 'button "Old"'))

    assert outcome.is_verified and outcome.result.verified


@pytest.mark.parametrize("expected, first, last, status", [
    ('button "Done"', screen(), (0.1, screen('button "Done"', app=NOTES)), FAILED),
    ('row "Trips"', screen('row "Trips"'), (0.1, screen('row "Trips"', 'button "Other"')), DONE),
    ('button "New"', screen(), (1.5, screen('button "New"')), DONE),
])
def test_evidence_in_another_app_from_an_earlier_step_or_from_the_start_never_verifies(expected, first, last, status):
    mac = Mac(screen('button "New"'))
    mac.on('press button "New"', (0.1, first))
    mac.on("key cmd+o", last)

    outcome = run_new(mac, 'press button "New"', "key cmd+o", expects=(expected,))

    assert (outcome.result.status, outcome.is_verified, outcome.result.verified) == (status, False, False)


def test_without_expectations_only_the_executor_can_verify():
    for effect in Effect:
        mac = Mac(screen('button "New"'))
        mac.answers['press button "New"'] = [Result(DONE, "", effect=effect)]
        assert run_new(mac, 'press button "New"').is_verified is (effect is Effect.VERIFIED)


def test_a_planner_line_waits_for_its_control_and_ends_when_its_effect_shows():
    mac = Mac(screen('button "Other"'))
    mac.coming = [(2.0, screen('button "New"'))]
    mac.on('press button "New"', (0.3, screen('textfield "Name"')))

    outcome = perform(mac, 'press button "New"')

    assert outcome.steps[0].appeared == ('textfield "Name"',)
    assert 2.3 <= mac.now < 2.6


def test_a_line_that_opens_an_app_belongs_to_the_app_it_opened():
    mac = Mac(screen(app=NOTES))
    mac.on('open_app "Finder"', (0.2, screen('button "New"')))

    outcome = perform(mac, 'open_app "Finder"')

    assert (outcome.steps[0].app, outcome.steps[0].app_name) == (FINDER, "Finder")
