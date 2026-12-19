import pytest

from runtime.actions import MAX_NUMBER_DIGITS, LineStream, ParseError, parse, parse_line
from runtime.linestream import MAX_ERROR_LENGTH

HUGE_DIGITS = "9" * 4301
LONGER_DIGITS = "9" * 5000

OVERSIZED_LINES = [
    f"press #{HUGE_DIGITS}",
    f'type #{HUGE_DIGITS} "text"',
    f"press #{HUGE_DIGITS} 10 20",
    f"press #1 {HUGE_DIGITS} 20",
    f"press #1 10 {HUGE_DIGITS}",
    f"open #{HUGE_DIGITS} 10 20",
    f"menu #1 {HUGE_DIGITS} 20",
    f"drag #{HUGE_DIGITS} #2",
    f"drag #1 #{HUGE_DIGITS}",
    f"drag #{HUGE_DIGITS} 10 20",
    f"drag #1 {HUGE_DIGITS} 20",
    f"drag #1 {HUGE_DIGITS} 20 30 40",
    f"drag #1 10 {HUGE_DIGITS} 30 40",
    f"drag #1 10 20 {HUGE_DIGITS} 40",
    f"drag #1 10 20 30 {HUGE_DIGITS}",
    f"drag #1 +{HUGE_DIGITS} -5",
    f"drag #1 -5 +{HUGE_DIGITS}",
]


@pytest.mark.parametrize("line", OVERSIZED_LINES)
def test_oversized_numbers_raise_a_bounded_parse_error(line: str) -> None:
    with pytest.raises(ParseError) as raised:
        parse_line(line)

    assert len(str(raised.value)) <= MAX_ERROR_LENGTH


@pytest.mark.parametrize("digits", ["9" * (MAX_NUMBER_DIGITS + 1), LONGER_DIGITS])
def test_numbers_beyond_the_digit_limit_name_the_limit(digits: str) -> None:
    with pytest.raises(ParseError) as raised:
        parse_line(f"press #{digits}")

    assert str(MAX_NUMBER_DIGITS) in str(raised.value)
    assert len(str(raised.value)) <= MAX_ERROR_LENGTH


def test_numbers_at_the_digit_limit_still_parse() -> None:
    digits = "9" * MAX_NUMBER_DIGITS

    action = parse_line(f"press #{digits}")

    assert action.target == int(digits)


def test_signed_offsets_and_unsigned_coordinates_keep_their_normal_syntax() -> None:
    offset = parse_line("drag #7 +40 -25")
    coordinates = parse_line("drag #7 0 300 520 320")
    click = parse_line("press #7 300 200")

    assert (offset.dx, offset.dy) == (40, -25)
    assert (coordinates.start, coordinates.end) == ((0, 300), (520, 320))
    assert click.start == (300, 200)


def test_parse_skips_oversized_lines_and_keeps_valid_actions() -> None:
    actions = parse(f"press #{HUGE_DIGITS}\ndrag #1 {HUGE_DIGITS} 20\ndone\n")

    assert [action.verb for action in actions] == ["done"]


def test_fragmented_oversized_drag_emits_no_action_and_bounds_errors() -> None:
    line = f"drag #{HUGE_DIGITS} +{HUGE_DIGITS} -{HUGE_DIGITS}\n"
    stream = LineStream()
    emitted = []
    for start in range(0, len(line), 1000):
        emitted.extend(stream.feed(line[start:start + 1000]))
    emitted.extend(stream.finish())

    assert emitted == []
    assert stream.emitted == 0
    assert len(stream.errors) == 1
    assert len(stream.errors[0]) <= MAX_ERROR_LENGTH


@pytest.mark.parametrize("line", OVERSIZED_LINES)
def test_line_stream_never_emits_an_action_for_an_oversized_line(line: str) -> None:
    stream = LineStream()
    emitted = stream.feed(line[:500]) + stream.feed(line[500:] + "\n")
    emitted.extend(stream.finish())

    assert emitted == []
    assert stream.emitted == 0
    assert len(stream.errors) == 1
    assert len(stream.errors[0]) <= MAX_ERROR_LENGTH


def test_line_stream_keeps_emitting_after_an_oversized_line() -> None:
    stream = LineStream()

    bad = stream.feed(f"drag #{HUGE_DIGITS} 10 20\n")
    good = stream.feed("press #2\ndone\n")

    assert bad == []
    assert [(action.verb, action.target, action.position) for action in good] == [
        ("press", 2, 0),
        ("done", None, 1),
    ]
    assert len(stream.errors) == 1
    assert len(stream.errors[0]) <= MAX_ERROR_LENGTH
