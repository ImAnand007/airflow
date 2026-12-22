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
    ('press #4 "Save changes"\npress #5 checkbox "Say \\"hi\\""\nopen #9 20 30 "Notes"\n',
     ["press #4", "press #5", "open #9 20 30"]),
    ('press #4 x y\nfocus #6 "Title"\n', ["press #4", "focus #6"]),
])
def test_a_line_written_another_way_is_still_read(reply: str, expected: list[str]) -> None:
    assert lines(reply) == expected


def test_a_name_copied_with_the_marks_of_the_request_is_the_one_on_the_screen() -> None:
    assert lines('press menu "File &gt; Export &amp;amp; print…"\n') == ['press menu "File > Export &amp; print…"']


def test_a_text_to_write_keeps_its_marks() -> None:
    assert lines('type #7 "a &gt; b"\n') == ['type #7 "a &gt; b"']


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
