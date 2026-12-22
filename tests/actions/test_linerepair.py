import pytest

from runtime.actions import LineStream


def lines(reply: str) -> list[str]:
    stream = LineStream()

    return [action.line() for action in [*stream.feed(reply), *stream.finish()]]


@pytest.mark.parametrize(("reply", "expected"), [
    ('select_text "one\ntwo\nthree"\npress #4\n', ['select_text "one\\ntwo\\nthree"', "press #4"]),
    ('type #7 "say \\"hi\\"\n\nbye"\n', ['type #7 "say \\"hi\\"\\n\\nbye"']),
    ("The file is selected.\n\n<invoke>press #4</invoke>\n<invoke>wait</invoke>", ["press #4", "wait"]),
    ('I will sort it.\n\n<invoke>type #74 "A1:B4"\nkey enter\npress #39\n</invoke>',
     ['type #74 "A1:B4"', "key enter", "press #39"]),
    ("<invoke>\npress #4\nwait</invoke>\n<invoke>\npress #5\n</invoke>\n", ["press #4", "wait", "press #5"]),
    ('<invoke>type #7 "one\ntwo"\nwait\n</invoke>', ['type #7 "one\\ntwo"', "wait"]),
    ('press #4 (checkbox "Bold")\nopen #9 20 30 (canvas "the board")\n', ["press #4", "open #9 20 30"]),
])
def test_a_line_written_another_way_is_still_read(reply: str, expected: list[str]) -> None:
    assert lines(reply) == expected


@pytest.mark.parametrize("reply", [
    '<invoke name="press">\npress #4\n</invoke>\n', "<think>press #4</think>\n", "<invoke>press #4</action>\npress #4\n",
    '<invoke>\n<parameter name="name">press</parameter>\npress #4\n</invoke>\n', "</invoke>\npress #4\n",
    "<invoke>\n<invoke>press #4\n</invoke>\n",
])
def test_any_other_markup_still_ends_the_reply(reply: str) -> None:
    assert lines(reply) == []


def test_a_text_that_never_closes_does_not_swallow_the_lines_after_it() -> None:
    assert lines('type #7 "hello\npress #4\npress #5\n') == ["press #4", "press #5"]


def test_a_line_that_stands_alone_is_given_at_once() -> None:
    assert [action.line() for action in LineStream().feed('type #7 "hello"\n')] == ['type #7 "hello"']
