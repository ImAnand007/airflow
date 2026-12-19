import pytest

from runtime.actions import (
    MAX_ERROR_LENGTH,
    MAX_ERRORS,
    MAX_LINE_LENGTH,
    LineStream,
    ParseError,
    parse_line,
)


def test_a_valid_action_line_at_the_length_limit_is_accepted():
    text = "x" * (MAX_LINE_LENGTH - 7)
    line = f'type "{text}"'
    stream = LineStream()

    action = parse_line(line)
    streamed = stream.feed(line + "\n")

    assert len(line) == MAX_LINE_LENGTH
    assert action is not None and action.text == text
    assert [item.text for item in streamed] == [text]
    assert stream.errors == []


def test_an_action_line_one_character_over_the_limit_is_rejected():
    overlong = 'type "' + "x" * (MAX_LINE_LENGTH - 6) + '"'
    stream = LineStream()

    with pytest.raises(ParseError) as raised:
        parse_line(overlong)

    assert len(overlong) == MAX_LINE_LENGTH + 1
    assert "too long" in str(raised.value)
    assert stream.feed(overlong + "\n") == []
    assert len(stream.errors) == 1


def test_an_overlong_line_cannot_parse_its_late_suffix_as_an_action():
    stream = LineStream()

    assert stream.feed("x" * (MAX_LINE_LENGTH + 1)) == []
    assert stream.feed("press #1\ndone\n")[0].line() == "done"
    assert [action.line() for action in stream.feed("press #2\n")] == ["press #2"]
    assert len(stream.errors) == 1


def test_a_never_ending_overlong_line_keeps_the_buffer_bounded():
    stream = LineStream()

    for _ in range(1000):
        assert stream.feed("x" * 1024) == []
        assert len(stream.buf) <= MAX_LINE_LENGTH

    assert len(stream.errors) == 1
    assert stream.finish() == []
    assert len(stream.errors) == 1


def test_a_fragmented_overlong_line_cannot_become_two_actions():
    stream = LineStream()
    stream.feed("x" * (MAX_LINE_LENGTH + 5))

    assert stream.feed("press #1\ndone\n")[0].line() == "done"
    assert stream.finish() == []
    assert len(stream.errors) == 1


def test_repeated_malformed_lines_keep_errors_bounded():
    stream = LineStream()
    malformed = "not an action " + "x" * 500

    actions = stream.feed((malformed + "\n") * (MAX_ERRORS + 20))
    terminal = stream.feed("done\n")

    assert actions == []
    assert len(stream.errors) == MAX_ERRORS
    assert all(len(error) <= MAX_ERROR_LENGTH for error in stream.errors)
    assert [action.verb for action in terminal] == ["done"]


def test_parse_error_text_is_bounded_for_a_long_malformed_line():
    line = "not a verb " + "x" * 10_000

    with pytest.raises(ParseError) as raised:
        parse_line(line)

    assert len(str(raised.value)) <= MAX_ERROR_LENGTH


def test_many_consecutive_newlines_in_one_delta_consume_no_line():
    stream = LineStream()

    actions = stream.feed("\n" * 50_000)
    after = stream.feed("press #1\n")

    assert actions == []
    assert stream.buf == ""
    assert stream.errors == []
    assert [action.line() for action in after] == ["press #1"]


def test_a_sequence_of_newline_only_deltas_keeps_streaming():
    stream = LineStream()
    actions = []

    for _ in range(1000):
        actions.extend(stream.feed("\n\n\n"))

    actions.extend(stream.feed("press #1\n"))

    assert [action.line() for action in actions] == ["press #1"]
    assert stream.buf == ""
    assert stream.errors == []


def test_fragmented_unterminated_lines_wait_for_their_newline_or_finish():
    stream = LineStream()

    assert stream.feed('open_app "Sp') == []
    assert stream.buf == 'open_app "Sp'
    assert stream.feed('otify"') == []
    emitted = stream.feed("\npress #12")

    assert [action.text for action in emitted] == ["Spotify"]
    assert stream.buf == "press #12"
    assert [action.line() for action in stream.finish()] == ["press #12"]


def test_a_valid_long_line_delivered_in_fragments_keeps_its_text():
    text = "y" * 20_000
    line = f'type "{text}"'
    stream = LineStream()
    actions = []

    for character in line:
        actions.extend(stream.feed(character))
    actions.extend(stream.feed("\n"))

    assert len(line) <= MAX_LINE_LENGTH
    assert [action.text for action in actions] == [text]
    assert stream.errors == []
