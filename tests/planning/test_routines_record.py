from runtime import site_catalog
from runtime.routines import record
from runtime.routines.schema import PLANNER, RoutineStep
from runtime.snapshot import Element

BUTTON = Element(1, "AXButton", "button", "Save")
FIELD = Element(2, "AXTextField", "textfield", "Search")
UNLABELLED = Element(3, "AXTextField", "textfield", "")


def finished(actions, elements=(BUTTON, FIELD), *, request="save the note",
             place="com.example.editor", **kwargs):
    return record.Finished(request=request, lang="es", app="com.example.editor",
                           place=place,
                           actions=tuple(record.SessionAction(line, status) for line, status in actions),
                           elements=tuple(elements), **kwargs)


def test_a_press_is_recorded_by_role_and_label_without_an_element_id():
    routine = record.build("save it", finished([("press #1", "done")]))

    assert routine is not None
    assert routine.steps == (RoutineStep("press", "button", "Save"),)


def test_typed_text_that_is_a_word_of_the_request_is_stored_as_an_ordinal():
    routine = record.build("buy coffee", finished([("press #2", "done"), ('type #2 "coffee"', "done")],
                                                  request="buy coffee online"))

    assert routine is not None
    assert routine.steps == (RoutineStep("press", "textfield", "Search"),
                             RoutineStep("type", ordinal=2, target_role="textfield", target_label="Search"))


def test_typed_text_absent_from_the_name_hands_back():
    routine = record.build("buy it", finished([('type #2 "coffee"', "done")], request="buy coffee"))

    assert routine is not None
    assert routine.steps == (RoutineStep(PLANNER),)


def test_typed_text_that_is_not_a_word_of_the_request_hands_back():
    routine = record.build("find it", finished([('type #2 "hola"', "done")]))

    assert routine is not None
    assert routine.steps == (RoutineStep(PLANNER),)


def test_an_unlabelled_control_hands_back_at_that_step():
    routine = record.build("find it", finished([("press #3", "done")], elements=(UNLABELLED,)))

    assert routine is not None
    assert routine.steps == (RoutineStep(PLANNER),)


def test_a_safe_key_and_an_opening_are_recorded_but_another_key_hands_back():
    routine = record.build("open it", finished([("key cmd+l", "done"), ('open_app "Notes"', "done")]))
    other = record.build("open it", finished([("key cmd+f", "done")]))

    assert routine is not None and routine.steps == (RoutineStep("key", text="cmd+l"),
                                                     RoutineStep("open_app", text="Notes"))
    assert other is not None and other.steps == (RoutineStep(PLANNER),)


def test_a_key_sent_several_times_hands_back_instead_of_being_replayed_once():
    routine = record.build("open it", finished([("key cmd+t x3", "done")]))

    assert routine is not None and routine.steps == (RoutineStep(PLANNER),)


def test_an_open_in_a_new_tab_is_recorded_with_the_tab():
    routine = record.build("open it", finished([('open_url "https://example.com/x" tab', "done")]))

    assert routine is not None
    assert routine.steps == (RoutineStep("open_url", text="https://example.com/x", opens_in_new_tab=True),)


def test_a_secure_field_refuses_the_whole_report():
    secure = Element(1, "AXTextField", "securefield", "Password", secure=True)

    assert record.build("login", finished([("press #1", "done")], elements=(secure,))) is None


def test_a_risky_action_refuses_the_whole_report():
    assert record.build("delete it", finished([("key cmd+delete", "done")])) is None


def test_a_refused_or_failed_report_is_refused():
    assert record.build("save it", finished([("press #1", "done")], refused=True)) is None
    assert record.build("save it", finished([("press #1", "failed")])) is None


def test_a_report_without_an_acknowledged_step_is_refused():
    assert record.build("save it", finished([("press #1", "noop")])) is None
    assert record.build("save it", finished([])) is None


def test_an_empty_or_too_long_name_is_refused():
    assert record.build("   ", finished([("press #1", "done")])) is None
    assert record.build("x" * 41, finished([("press #1", "done")])) is None


def test_the_name_is_folded_and_the_place_kept():
    routine = record.build("  Save  It ", finished([("press #1", "done")]))

    assert routine is not None
    assert routine.name == "save it" and routine.app == "com.example.editor"


def test_a_page_address_is_stored_without_its_query_or_fragment():
    routine = record.build("save it", finished([("press #1", "done")],
                                               place="https://example.com/board?page=2#top"))

    assert routine is not None
    assert routine.place == "https://example.com/board"


def test_a_page_address_is_stored_without_its_user_info():
    routine = record.build("save it", finished([("press #1", "done")],
                                               place="https://user:pass@example.com/board"))

    assert routine is not None
    assert routine.place == "https://example.com/board"


def test_a_named_data_rule_keeps_only_the_parameters_it_names():
    configuration = site_catalog.config()
    original = configuration.get("routines")
    configuration["routines"] = {"keep_query_parameters": ["page"]}
    try:
        routine = record.build("save it", finished([("press #1", "done")],
                                                   place="https://example.com/board?page=2&sort=date"))
    finally:
        configuration["routines"] = original

    assert routine is not None
    assert routine.place == "https://example.com/board?page=2"


def test_a_named_parameter_is_not_kept_from_an_address_the_masking_refuses():
    configuration = site_catalog.config()
    original = configuration.get("routines")
    configuration["routines"] = {"keep_query_parameters": ["page"]}
    try:
        routine = record.build("save it", finished([("press #1", "done")],
                                                   place="https://example.com/board?page=2&token=secret"))
    finally:
        configuration["routines"] = original

    assert routine is not None
    assert routine.place == "https://example.com/board"


def test_a_place_that_is_not_a_page_address_is_kept_as_it_is():
    routine = record.build("save it", finished([("press #1", "done")], place="com.example.editor"))

    assert routine is not None
    assert routine.place == "com.example.editor"
