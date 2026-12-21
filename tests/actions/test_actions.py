import pytest

from runtime.actions import TREE_CHANGING, Action, LineStream, ParseError, parse, parse_line


def test_every_line_of_the_format():
    assert parse_line('open_app "Spotify"') == Action("open_app", text="Spotify", raw='open_app "Spotify"')
    assert parse_line("press #12").target == 12
    a = parse_line('type #7 "Spinetta"')
    assert (a.verb, a.target, a.text) == ("type", 7, "Spinetta")
    assert parse_line('type "hola che"').target is None
    assert parse_line("key cmd+l").text == "cmd+l"
    assert parse_line("key Cmd + Shift + G").text == "cmd+shift+g"
    assert parse_line('open_url "https://example.com/a?b=1"').text == "https://example.com/a?b=1"
    d = parse_line('draw circle #12 "acá"')
    assert (d.shape, d.target, d.text) == ("circle", 12, "acá")
    assert parse_line('confirm "¿Mando el mail a Franco?"').text == "¿Mando el mail a Franco?"
    assert parse_line("done").verb == "done"


def test_round_trip_and_escapes():
    a = parse_line(r'type #3 "say \"hi\""')
    assert a.text == 'say "hi"'
    assert parse_line(a.line()).text == a.text


@pytest.mark.parametrize("bad", ["press", "press twelve", 'open_app Spotify', "key", "click #3", "done now", 'press #3 "x"'])
def test_invalid_lines_are_rejected(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


def test_noise_is_ignored():
    assert parse_line("") is None
    assert parse_line("```") is None
    assert [a.verb for a in parse('Sure!\n1. open_app "Notes"\n- press #2\n\ndone\n')] == ["open_app", "press", "done"]


@pytest.mark.parametrize("direction", ["down", "up", "top", "bottom"])
def test_a_scroll_line_round_trips(direction):
    a = parse_line(f"scroll {direction}")
    assert (a.verb, a.target, a.text) == ("scroll", None, direction)
    assert a.line() == f"scroll {direction}"
    assert parse_line(a.line()) == a


def test_a_scroll_to_an_element_round_trips():
    a = parse_line("scroll #12")
    assert (a.verb, a.target, a.text) == ("scroll", 12, None)
    assert a.line() == "scroll #12"
    assert parse_line(a.line()) == a
    assert "scroll" in TREE_CHANGING                 # what is on screen moved: the ids of the old read are stale


@pytest.mark.parametrize("bad", ["scroll", "scroll down up", "scroll #3 down", "scroll down #3",
                                 "scroll sideways", 'scroll "down" up', "scroll circle #2", "scroll text"])
def test_scroll_needs_exactly_one_direction_or_target(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


def test_a_drag_onto_an_element_round_trips():
    a = parse_line("drag #3 #7")
    assert (a.verb, a.target, a.target2) == ("drag", 3, 7)
    assert (a.dx, a.dy) == (None, None)
    assert a.line() == "drag #3 #7"
    assert parse_line(a.line()) == a
    assert "drag" in TREE_CHANGING


@pytest.mark.parametrize("dx,dy", [(120, 0), (-40, 25), (0, -300)])
def test_a_drag_by_an_offset_round_trips(dx, dy):
    a = parse_line(f"drag #7 {dx} {dy}")
    assert (a.verb, a.target, a.target2) == ("drag", 7, None)
    assert (a.dx, a.dy) == (dx, dy)
    assert a.line() == f"drag #7 {dx} {dy}"
    assert parse_line(a.line()) == a


@pytest.mark.parametrize("bad", ["drag", "drag #3", "drag #3 #", "drag #3 #4 #5", "drag 3 4",
                                 "drag #3 120", "drag #3 120 0 extra", "drag #3 1.5 0",
                                 'drag #3 "x"', "drag #3 #4 5", "drag #3 +", "drag #3 120 "])
def test_a_malformed_drag_is_rejected(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


def test_streaming_yields_a_line_as_soon_as_it_is_complete():
    s = LineStream()
    assert s.feed('open_app "Spo') == []
    assert [a.text for a in s.feed('tify"\npress #')] == ["Spotify"]
    assert [a.target for a in s.feed("4\n")] == [4]
    assert [a.verb for a in s.feed("done")] == []
    assert [a.verb for a in s.finish()] == ["done"]


def test_each_streamed_line_carries_its_position_in_the_reply():
    s = LineStream()
    first = s.feed('type "ja"\nnot a line\ntype "ja"\n') + s.finish()
    again = LineStream().feed('type "ja"\n')

    assert [a.position for a in first] == [0, 1] and [a.position for a in again] == [0]
    assert first[0] == first[1] == again[0] and parse_line('type "ja"').position is None


@pytest.mark.parametrize("line", [
    "copy", "copy #12", 'copy "un texto"', "paste", "paste #12", "select all", "back", "forward",
    "tab new", "tab close", "tab next", "tab previous", "focus #12", "read", 'answer "listo"'])
def test_every_new_line_round_trips(line):
    a = parse_line(line)
    assert a.line() == line
    assert parse_line(a.line()) == a


def test_what_each_new_line_carries():
    assert parse_line("copy").text is None and parse_line("copy").target is None
    assert parse_line("copy #3").target == 3
    assert parse_line('copy "hola"').text == "hola"
    assert parse_line("paste #4").target == 4
    assert parse_line("select all").text == "all"
    assert parse_line("tab previous").text == "previous"
    assert parse_line("focus #7").target == 7


def test_which_new_verbs_change_the_tree():
    for verb in ("paste", "back", "forward", "tab"):
        assert verb in TREE_CHANGING
    for verb in ("copy", "select", "focus", "read", "answer"):
        assert verb not in TREE_CHANGING


def test_an_open_url_in_a_new_tab_round_trips():
    action = parse_line('open_url "https://example.com/a?b=1" tab')

    assert (action.verb, action.text, action.opens_in_new_tab) == ("open_url", "https://example.com/a?b=1", True)
    assert action.line() == 'open_url "https://example.com/a?b=1" tab'
    assert parse_line(action.line()) == action


def test_an_open_url_without_the_word_stays_in_the_tab_in_front():
    action = parse_line('open_url "https://example.com"')

    assert action.opens_in_new_tab is False
    assert action.line() == 'open_url "https://example.com"'


@pytest.mark.parametrize("bad", ["open_url tab", 'open_url "https://example.com" new',
                                 'open_url "https://example.com" tab extra',
                                 'open_url "https://example.com" #2', 'open_url "https://example.com" "tab"'])
def test_a_malformed_open_url_is_rejected(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


def test_a_save_line_round_trips():
    action = parse_line('save "~/Documents/nota.txt"')

    assert (action.verb, action.target, action.text) == ("save", None, "~/Documents/nota.txt")
    assert action.line() == 'save "~/Documents/nota.txt"'
    assert parse_line(action.line()) == action
    assert "save" in TREE_CHANGING                 # the panel it opens and the file it writes change the window


@pytest.mark.parametrize("bad", ["save", "save x", 'save ""', "save #2", 'save "a" extra', "save #2 extra"])
def test_a_malformed_save_line_is_rejected(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


@pytest.mark.parametrize("bad", [
    "copy #1 #2", 'copy #1 "x"', 'copy ""', "copy all", "copy #x",
    'paste "x"', "paste all", "paste #1 all",
    "select", "select none", "select #2", 'select "all"', "select all extra",
    "tab", "tab sideways", "tab #2", 'tab "new"', "tab next extra",
    "focus", 'focus "x"', "focus #1 all",
    "read now", "back #2", 'forward "x"', "answer", "answer x", "answer #1"])
def test_a_malformed_new_line_is_rejected(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


def test_a_drag_between_two_points_inside_an_element_round_trips():
    action = parse_line("drag #1 300 200 520 320")

    assert (action.verb, action.target, action.start, action.end) == ("drag", 1, (300, 200), (520, 320))
    assert action.line() == "drag #1 300 200 520 320"
    assert parse_line("drag #1 40 -20").start is None           # the offset form is still its own
