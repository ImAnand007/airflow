import pytest

from runtime.actions import LineStream


def lines(reply: str) -> list[str]:
    stream = LineStream()

    return [action.line() for action in [*stream.feed(reply), *stream.finish()]]


@pytest.mark.parametrize(("reply", "expected"), [
    ('select_text "one\ntwo\nthree"\npress #4\n', ['select_text "one\\ntwo\\nthree"', "press #4"]),
    ('type #7 "say \\"hi\\"\n\nbye"\n', ['type #7 "say \\"hi\\"\\n\\nbye"']),
    ('press #4 (checkbox "Bold")\nopen #9 20 30 (canvas "the board")\n', ["press #4", "open #9 20 30"]),
])
def test_a_line_written_another_way_is_still_read(reply: str, expected: list[str]) -> None:
    assert lines(reply) == expected


def test_a_text_that_never_closes_does_not_swallow_the_lines_after_it() -> None:
    assert lines('type #7 "hello\npress #4\npress #5\n') == ["press #4", "press #5"]


def test_a_line_that_stands_alone_is_given_at_once() -> None:
    assert [action.line() for action in LineStream().feed('type #7 "hello"\n')] == ['type #7 "hello"']
