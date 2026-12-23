from __future__ import annotations

import pytest

from benchmark.instant.cases import LANGUAGES, PARTS, load
from benchmark.instant.replay import judge, partials, replay
from benchmark.instant.schema import MODEL, Case, Verdict

LEAST_COMMANDS_PER_LANGUAGE = 150
LEAST_RIGHT = {"development": 0.95, "second": 0.80, "roads": 1.0}
MOST_FALSE_TRIGGERS = {"development": 0, "second": 1, "roads": 0}


def _case(*expected: str, said: str = "open notes", scene: str = "page") -> Case:
    return Case("en", scene, "open", said, tuple((line,) for line in expected))


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_language_has_its_list_and_no_command_is_in_both_parts(language: str) -> None:
    parts = [load(part, [language]) for part in PARTS]
    said = [case.said for cases in parts for case in cases]

    assert sum(case.is_command for cases in parts for case in cases) >= LEAST_COMMANDS_PER_LANGUAGE
    assert not {case.said for case in parts[0] if case.is_command} & {case.said for case in parts[1]}
    assert all(text == text.strip() for text in said)


def test_a_word_is_heard_cut_first_and_then_twice_whole() -> None:
    assert partials("go notes") == [("go", 1), ("go", 1), ("go no", 1), ("go notes", 0), ("go notes", 0)]


def test_a_line_nobody_asked_for_is_wrong_and_an_unfinished_command_is_a_models() -> None:
    wanted = _case('open_app "Notes"', "tab new")

    assert judge(wanted, ['open_app "Notes"', "key cmd+t"], []) is Verdict.RIGHT
    assert judge(wanted, ['open_app "Notes"'], ["planner"]) is Verdict.ASKED
    assert judge(wanted, ['open_app "Mail"'], []) is Verdict.WRONG


def test_a_text_for_a_model_is_right_only_while_no_rule_acts_on_it() -> None:
    assert judge(_case(), [], ["planner"]) is Verdict.RIGHT
    assert judge(_case(), ["scroll down"], []) is Verdict.WRONG
    assert judge(_case('open_app "Notes"', MODEL), ['open_app "Notes"'], ["planner"]) is Verdict.RIGHT


def test_a_page_that_only_leads_to_its_own_results_may_be_skipped() -> None:
    wanted = _case('open_url "https://www.youtube.com"', 'open_url "https://www.youtube.com/results?search_query=a b"')

    assert judge(wanted, ['open_url "https://www.youtube.com/results?search_query=a+b"'], []) is Verdict.RIGHT


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("part", list(LEAST_RIGHT))
def test_the_rules_keep_carrying_out_the_everyday_commands(part: str, language: str) -> None:
    outcomes = replay(load(part, [language]))
    commands = [outcome for outcome in outcomes if outcome.case.is_command]
    false_triggers = [outcome.case.said for outcome in outcomes
                      if not outcome.case.is_command and outcome.verdict is Verdict.WRONG]

    assert sum(outcome.is_instant for outcome in commands) >= LEAST_RIGHT[part] * len(commands)
    assert len(false_triggers) <= MOST_FALSE_TRIGGERS[part], false_triggers


def test_an_app_is_opened_before_the_sentence_ends_and_nobody_is_asked() -> None:
    (outcome,) = replay([_case('open_app "Notes"')])

    assert outcome.is_instant and not outcome.asked
    assert [heard.moment for heard in outcome.lines] == ["word 2"]
