from runtime.routines import replay
from runtime.routines.schema import PLANNER, Routine, RoutineStep
from runtime.snapshot import Element, Snapshot

SAVE = Element(5, "AXButton", "button", "Save")
CANCEL = Element(6, "AXButton", "button", "Cancel")


def screen(elements):
    return Snapshot(app={"name": "Editor", "bundle_id": "com.example.editor"}, elements=list(elements))


def routine(*steps, name="save it"):
    return Routine(name=name, app="com.example.editor", place="com.example.editor", lang="es",
                   steps=tuple(steps))


def test_a_press_resolves_to_the_element_id_on_this_screen():
    result = replay.replay(routine(RoutineStep("press", "button", "Save")), screen([SAVE]))

    assert result.lines == ("press #5",)
    assert result.completed == 1 and result.handed_back is False


def test_an_ambiguous_label_hands_back_at_once():
    other_save = Element(7, "AXButton", "button", "Save")
    result = replay.replay(routine(RoutineStep("press", "button", "Save")), screen([SAVE, other_save]))

    assert result.lines == () and result.handed_back is True


def test_a_step_that_does_not_resolve_hands_back_with_the_progress_so_far():
    steps = (RoutineStep("press", "button", "Save"), RoutineStep("press", "button", "Cancel"))
    result = replay.replay(routine(*steps), screen([SAVE]))

    assert result.lines == ("press #5",)
    assert result.completed == 1 and result.handed_back is True


def test_a_planner_step_hands_back():
    result = replay.replay(routine(RoutineStep("press", "button", "Save"), RoutineStep(PLANNER)),
                           screen([SAVE]))

    assert result.lines == ("press #5",) and result.handed_back is True


def test_a_typed_step_takes_its_word_from_the_request():
    field = Element(8, "AXTextField", "textfield", "Search")
    step = RoutineStep("type", ordinal=2, target_role="textfield", target_label="Search")
    result = replay.replay(routine(step), screen([field]), request="buy coffee")

    assert result.lines == ('type #8 "coffee"',) and result.handed_back is False


def test_a_typed_step_defaults_to_the_words_of_the_routine_name():
    field = Element(8, "AXTextField", "textfield", "Search")
    step = RoutineStep("type", ordinal=2, target_role="textfield", target_label="Search")
    result = replay.replay(routine(step, name="buy coffee"), screen([field]))

    assert result.lines == ('type #8 "coffee"',) and result.handed_back is False


def test_typing_never_falls_back_to_a_focused_or_ambiguous_field():
    focused = Element(8, "AXTextField", "textfield", "Other", focused=True)
    first = Element(9, "AXTextField", "textfield", "Search")
    second = Element(10, "AXTextField", "textfield", "Search")
    for step, elements in (
        (RoutineStep("type", ordinal=2), [focused]),
        (RoutineStep("type", ordinal=2, target_role="textfield", target_label="Search"), [focused]),
        (RoutineStep("type", ordinal=2, target_role="textfield", target_label="Search"), [focused, first, second]),
    ):
        result = replay.replay(routine(step, name="buy coffee"), screen(elements))

        assert result.lines == () and result.handed_back


def test_a_typed_ordinal_out_of_range_hands_back():
    result = replay.replay(routine(RoutineStep("type", ordinal=4)), screen([SAVE]), request="buy coffee")

    assert result.lines == () and result.handed_back is True


def test_a_disabled_or_offscreen_element_does_not_resolve():
    disabled = Element(5, "AXButton", "button", "Save", enabled=False)
    offscreen = Element(5, "AXButton", "button", "Save", offscreen=True)

    assert replay.replay(routine(RoutineStep("press", "button", "Save")), screen([disabled])).handed_back
    assert replay.replay(routine(RoutineStep("press", "button", "Save")), screen([offscreen])).handed_back


def test_key_and_opening_steps_carry_their_value():
    steps = (RoutineStep("key", text="cmd+l"), RoutineStep("open_app", text="Notes"))

    result = replay.replay(routine(*steps), screen([SAVE]))

    assert result.lines == ("key cmd+l", 'open_app "Notes"') and result.handed_back is False


def test_an_opening_step_in_a_new_tab_replays_with_the_tab():
    step = RoutineStep("open_url", text="https://example.com/x", opens_in_new_tab=True)

    result = replay.replay(routine(step), screen([SAVE]))

    assert result.lines == ('open_url "https://example.com/x" tab',) and result.handed_back is False


def test_a_malformed_saved_action_hands_back_without_executing_it():
    result = replay.replay(routine(RoutineStep("key", text='cmd+"broken')), screen([SAVE]))

    assert result.lines == () and result.handed_back


def test_a_typed_step_keeps_the_accent_of_the_word_as_said():
    field = Element(8, "AXTextField", "textfield", "Search")
    step = RoutineStep("type", ordinal=2, target_role="textfield", target_label="Search")

    result = replay.replay(routine(step, name="buy cafe"), screen([field]), request="buy café")

    assert result.lines == ('type #8 "café"',) and result.handed_back is False


def test_a_step_that_keeps_its_control_and_carries_no_risk_verifies():
    assert replay.verify(RoutineStep("press", "button", "Save"), screen([SAVE]), "press #5") is True


def test_a_step_whose_target_is_not_the_recorded_control_does_not_verify():
    other = Element(7, "AXButton", "button", "Cancel")

    assert replay.verify(RoutineStep("press", "button", "Save"), screen([other]), "press #7") is False


def test_a_key_step_that_became_risky_does_not_verify():
    chat = Snapshot(app={"name": "Chat", "bundle_id": "com.apple.MobileSMS"}, elements=[SAVE])

    assert replay.verify(RoutineStep("key", text="enter"), chat, "key enter") is False


def test_a_key_step_that_stays_safe_verifies():
    assert replay.verify(RoutineStep("key", text="enter"), screen([SAVE]), "key enter") is True
