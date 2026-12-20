from __future__ import annotations

from runtime.actions import parse
from runtime.guide.steps import number_steps


def test_draw_lines_are_numbered_in_order() -> None:
    reply = 'draw circle #1 "One"\nanswer "hello"\ndraw arrow #2 "Two"\nnote "x"\ndone'

    steps = number_steps(parse(reply))

    assert [step.number for step in steps] == [1, 2]
    assert [step.label for step in steps] == ["One", "Two"]
    assert [step.action.target for step in steps] == [1, 2]
    assert [step.action.shape for step in steps] == ["circle", "arrow"]


def test_a_reply_without_a_draw_has_no_steps() -> None:
    assert number_steps(parse('answer "nothing to point at"\ndone')) == []


def test_a_draw_without_a_label_keeps_an_empty_label() -> None:
    steps = number_steps(parse("draw box #3"))

    assert [step.label for step in steps] == [""]


def test_a_label_keeps_only_single_spaces() -> None:
    steps = number_steps(parse('draw text #4 "  Open   the  menu "'))

    assert [step.label for step in steps] == ["Open the menu"]


def test_numbering_restarts_with_each_reply() -> None:
    first = number_steps(parse('draw circle #1 "A"'))
    second = number_steps(parse('draw circle #2 "B"'))

    assert [step.number for step in first] == [1]
    assert [step.number for step in second] == [1]


def test_no_actions_give_no_steps() -> None:
    assert number_steps([]) == []
