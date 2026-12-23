import pytest

from runtime.aheadplanner import AskedAhead
from runtime.errors import BrainError
from runtime.intelligence.catalog import FAST, THINKING
from runtime.live import LiveCommand, LiveReport
from tests.support.ahead_form import CALL_COST, CLAUSE, LONGER, TEXT, PaidBrain, form_command
from tests.support.waiting import wait_until

PRESS = ("press #1", "done")
OTHER_PRESS = ("press #2", "done")


def ask_ahead(command: LiveCommand, text: str, quiet_ms: float = 160) -> None:
    calls = command.drafter.calls
    command.update(text, "en", quiet_ms=quiet_ms)

    assert command.drafter.calls == calls + 1
    assert wait_until(lambda: command.drafter.current.is_closed)


def is_every_call_counted(report: LiveReport, brain: PaidBrain) -> bool:
    calls = len(brain.requests)

    return report.cloud_calls == calls and report.cost_usd == pytest.approx(calls * CALL_COST)


def test_the_first_turn_is_asked_while_speaking_and_runs_only_when_the_sentence_ends(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, executor, _ = form_command(monkeypatch, request, brain)

    ask_ahead(command, TEXT)
    assert len(brain.requests) == 1 and executor.ran == []

    report = command.finish(TEXT, "en")

    assert [asked[3] for asked in brain.requests].count([]) == 1 and executor.ran == ["press #1"]
    assert command.draft_used and is_every_call_counted(report, brain)


@pytest.mark.parametrize(("text", "is_task"), [(TEXT, True), (CLAUSE, False)])
def test_what_is_asked_while_speaking_is_the_request_the_first_turn_sends(monkeypatch, request, text, is_task):
    ahead, ordinary = PaidBrain(PRESS), PaidBrain(PRESS)
    command, _, _ = form_command(monkeypatch, request, ahead)
    command.router.tasks = is_task
    ask_ahead(command, text)
    command.close()
    waiting, _, _ = form_command(monkeypatch, request, ordinary, first_turn=False)
    waiting.router.tasks = is_task

    waiting.update(text, "en", quiet_ms=320)
    assert ordinary.requests == []
    waiting.finish(text, "en")

    assert ahead.requests == ordinary.requests[:1]
    picture, notes = ahead.requests[0][-1], ahead.requests[0][-2]
    assert picture and any(note.startswith("In front: Chrome") for note in notes)


def test_words_that_went_on_drop_the_first_question_and_its_cost_is_counted(monkeypatch, request):
    brain = PaidBrain(PRESS, OTHER_PRESS)
    command, executor, _ = form_command(monkeypatch, request, brain)
    ask_ahead(command, TEXT)

    ask_ahead(command, LONGER, quiet_ms=240)
    report = command.finish(LONGER, "en")

    assert executor.ran == ["press #2"] and [asked[1] for asked in brain.requests][:2] == [TEXT, LONGER]
    assert command.draft_used and is_every_call_counted(report, brain)


def test_what_was_asked_for_a_command_with_no_report_is_logged_and_not_charged_to_the_next(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, _, _ = form_command(monkeypatch, request, brain)
    logged: list[str] = []
    command.log = logged.append
    ask_ahead(command, TEXT)
    command.cancel()

    command.start()
    report = command.finish("", "en")

    assert len(brain.requests) == 1 and (report.cloud_calls, report.cost_usd) == (0, 0.0)
    assert [line for line in logged if "asked for nothing" in line] == ["  ahead    1 asked for nothing, $0.00100"]


def test_a_command_that_broke_leaves_nothing_to_charge_to_the_next(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, _, _ = form_command(monkeypatch, request, brain)
    ask_ahead(command, TEXT)
    parse, command.router.parse = command.router.parse, None

    assert command.finish(TEXT, "en").error
    command.router.parse = parse
    command.start()
    report = command.finish("", "en")

    assert len(brain.requests) == 1 and (report.cloud_calls, report.cost_usd) == (0, 0.0)


def test_final_words_that_differ_are_asked_again(monkeypatch, request):
    brain = PaidBrain(PRESS, OTHER_PRESS)
    command, executor, _ = form_command(monkeypatch, request, brain)
    ask_ahead(command, TEXT)

    report = command.finish(LONGER, "en")

    assert executor.ran == ["press #2"] and not command.draft_used
    assert is_every_call_counted(report, brain)


def test_a_screen_that_changed_since_speech_began_is_asked_again(monkeypatch, request):
    brain = PaidBrain(PRESS, OTHER_PRESS)
    command, executor, watch = form_command(monkeypatch, request, brain)
    ask_ahead(command, TEXT)

    watch.count += 1
    command.finish(TEXT, "en")

    assert executor.ran == ["press #2"] and not command.draft_used


def test_nothing_is_asked_while_the_voice_has_not_been_quiet_long_enough(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, _, _ = form_command(monkeypatch, request, brain)

    for quiet_ms in (0, 0, 80, 80):
        command.update(TEXT, "en", quiet_ms=quiet_ms, fresh=False)

    assert command.drafter.calls == 0 and brain.requests == []


def test_a_comma_does_not_take_the_second_question(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, _, _ = form_command(monkeypatch, request, brain)
    ask_ahead(command, TEXT)

    command.update(LONGER, "en", quiet_ms=160)

    assert command.drafter.calls == 1


def test_a_sentence_never_asks_more_than_twice(monkeypatch, request):
    brain = PaidBrain(PRESS, OTHER_PRESS)
    command, _, _ = form_command(monkeypatch, request, brain)
    ask_ahead(command, TEXT)
    ask_ahead(command, LONGER, quiet_ms=240)

    command.update(TEXT, "en", quiet_ms=320)

    assert command.drafter.calls == 2 and len(brain.requests) == 2


def test_a_single_clause_the_rules_leave_to_a_model_is_asked_ahead_too(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, executor, _ = form_command(monkeypatch, request, brain)
    command.router.tasks = False

    ask_ahead(command, CLAUSE)
    command.finish(CLAUSE, "en")

    assert executor.ran == ["press #1"] and command.draft_used


def test_as_shipped_nothing_is_asked_while_speaking(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, _, _ = form_command(monkeypatch, request, brain, first_turn=False)

    command.update(TEXT, "en", quiet_ms=320)

    assert command.drafter.calls == 0 and brain.requests == []


def test_the_question_is_asked_on_a_planner_of_its_own_with_the_tier_of_a_task():
    brain = PaidBrain(PRESS)
    brain.tier = FAST

    asked = AskedAhead(brain, lambda: None)

    assert asked.planner is not brain and asked.planner.tier == THINKING and brain.tier == FAST


def test_a_question_that_failed_before_its_first_line_is_asked_again(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, executor, _ = form_command(monkeypatch, request, brain)
    brain.failures = [BrainError("the network dropped")]
    ask_ahead(command, TEXT)

    command.finish(TEXT, "en")

    assert executor.ran == ["press #1"] and not command.draft_used


def test_a_window_with_sensitive_content_is_not_shown_before_the_sentence_ends(monkeypatch, request):
    brain = PaidBrain(PRESS)
    command, _, _ = form_command(monkeypatch, request, brain)
    command.pre_snap.texts.append("card number 4111 1111 1111 1111")

    ask_ahead(command, TEXT)

    assert brain.requests == []
