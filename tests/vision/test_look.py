"""Seeing the screen for one turn, and acting on a point of it. Fakes only: no screen is captured."""
from collections.abc import Callable
from types import SimpleNamespace

import pytest
from PIL import Image

import runtime.session as S
from runtime import ground, look, pointwords, preferences, surface
from runtime.actions import Action, ParseError, parse, parse_line
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.executor import DONE, FAILED, REFUSED, Executor, Result
from runtime.planner import Call
from runtime.safety import AllowAll, DenyAll, StopFlag
from runtime.session import Session
from tests.support.vision_capture import BOARD, PictureReader, WindowPixels, picture_request, render

WINDOW = [0.0, 0.0, 800.0, 600.0]


def whiteboard() -> Snapshot:
    """Build a bound browser canvas with its surrounding tools."""
    app = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
    frame = [100.0, 100.0, 600.0, 400.0]
    canvas = Element(1, "AXImage", "canvas", surface.surface_label(frame), frame=frame, handle="c", in_web=True)
    tools = [Element(i, "AXButton", "button", f"Tool {i}", frame=[10.0 * i, 10.0, 30.0, 30.0], handle=f"b{i}")
             for i in range(2, 9)]

    return Snapshot(app=app, window="Board", binding=BOARD, elements=[canvas, *tools])


def bare_window() -> Snapshot:
    """Build a native window with only a Home button."""
    app = {"name": "iPhone Mirroring", "bundle_id": "com.apple.ScreenContinuity", "pid": 9}
    home = Element(1, "AXButton", "button", "Home", frame=[5.0, 5.0, 20.0, 20.0], handle="h")

    return Snapshot(app=app, window="iPhone", binding=Binding("phone"), elements=[home])


def pixels_for(snapshot: Snapshot) -> WindowPixels:
    """Provide a synthetic two-pixel-per-point window."""
    return WindowPixels(snapshot.app["pid"], Image.new("RGB", (1600, 1200), "white"), WINDOW)


@pytest.fixture
def seeing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable picture consent for this test."""
    monkeypatch.setenv("FREEFALL_LOOK", "1")


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


# ------------------------------------------------------------------------------------ the lines
def test_a_click_on_a_point_round_trips_for_press_open_and_menu():
    for verb in ("press", "open", "menu"):
        action = parse_line(f"{verb} #4 320 180")
        assert (action.verb, action.target, action.start) == (verb, 4, (320, 180))
        assert action.line() == f"{verb} #4 320 180"
    assert parse_line("look").verb == "look"


@pytest.mark.parametrize("bad", ["press #4 320", "press #4 320 180 9", "press 320 180", "look #3", 'look "x"'])
def test_a_malformed_point_or_look_is_rejected(bad):
    with pytest.raises(ParseError):
        parse_line(bad)


# ---------------------------------------------------------------------------------- the picture
def test_the_picture_is_of_the_surface_one_pixel_a_point(seeing):
    snap = whiteboard()

    picture = render(snap, pixels_for(snap))

    assert (picture.element_id, picture.width, picture.height) == (1, 600, 400)
    assert picture.data_url.startswith("data:image/jpeg;base64,") and "#1" in picture.note()
    assert len(snap.elements) == 8                       # nothing was added: the surface was already there


def test_a_window_with_no_surface_becomes_an_element_whose_points_can_be_named(seeing):
    snap = bare_window()

    picture = render(snap, pixels_for(snap))

    window = snap.get(picture.element_id)
    assert (window.kind, window.frame, window.seen) == ("canvas", WINDOW, True)
    assert (picture.width, picture.height) == (800, 600)


def test_a_picture_of_a_drawing_surface_is_told_apart_from_one_of_a_whole_window(seeing):
    board, window = whiteboard(), bare_window()

    of_board = render(board, pixels_for(board))
    of_window = render(window, pixels_for(window))

    assert look.is_of_a_surface(board, of_board) is True
    assert look.is_of_a_surface(window, of_window) is False


def test_no_picture_when_the_screen_may_not_be_looked_at(seeing):
    snapshot = whiteboard()
    pixels = pixels_for(snapshot)
    request = picture_request(PictureReader(snapshot), pixels, lambda: False)

    assert request.take(snapshot) is None
    assert pixels.grabs == 0


def test_looking_is_off_unless_it_is_turned_on(monkeypatch):
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)
    monkeypatch.delenv("CHE_LOOK", raising=False)
    assert look.is_enabled() is False
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    assert look.is_enabled() is True


def test_looking_follows_the_persons_choice_when_the_environment_is_silent(monkeypatch, tmp_path):
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)
    monkeypatch.delenv("CHE_LOOK", raising=False)
    preferences.save(preferences.Preferences(look=True), str(tmp_path / "settings.json"))

    assert look.is_enabled() is True


def test_the_environment_decides_over_the_persons_choice(monkeypatch, tmp_path):
    preferences.save(preferences.Preferences(look=True), str(tmp_path / "settings.json"))
    monkeypatch.delenv("FREEFALL_LOOK", raising=False)
    monkeypatch.setenv("CHE_LOOK", "0")

    assert look.is_enabled() is False


# ------------------------------------------------------------------------- a click on a point
class Reader(PictureReader):
    def __init__(self) -> None:
        super().__init__(whiteboard())


@pytest.fixture
def hand(monkeypatch):
    clicks, dragged = [], []
    monkeypatch.setattr(pointwords, "under", lambda reader, pid, x, y, **k: pointwords.Under(words=""))
    return SimpleNamespace(clicks=clicks, drags=dragged, pointer_position=lambda: (0.0, 0.0),
        glide_to=lambda *a, **k: True, drag=lambda x1, y1, x2, y2, **k: dragged.append((x1, y1, x2, y2)) or True,
        click=lambda x, y, count=1, **kwargs: clicks.append((x, y, count, kwargs.get("button", "left"))))


def test_each_verb_clicks_its_own_way_on_the_point(hand):
    ex = Executor(Reader(), AllowAll(), input_device=hand)

    for line in ("press #1 300 200", "open #1 300 200", "menu #1 300 200"):
        assert ex.run(parse_line(line), whiteboard(), "en").status == DONE

    assert hand.clicks == [(400.0, 300.0, 1, "left"), (400.0, 300.0, 2, "left"), (400.0, 300.0, 1, "right")]


def test_a_point_outside_the_element_is_never_clicked(hand):
    result = Executor(Reader(), AllowAll(), input_device=hand).run(parse_line("press #1 700 200"), whiteboard(), "en")

    assert result.status == FAILED and hand.clicks == []


def test_a_click_on_a_point_is_judged_by_the_words_that_are_there(hand, monkeypatch):
    monkeypatch.setattr(pointwords, "under", lambda reader, pid, x, y, **k: pointwords.Under(words="Draft | Send message"))

    for line in ("press #1 300 200", "open #1 300 200", "drag #1 300 200 300 200", "drag #1 300 200 303 201"):
        result = Executor(Reader(), DenyAll(), input_device=hand).run(parse_line(line), whiteboard(), "en")
        assert result.status == REFUSED, line               # the rules asked, and the answer was no
    assert hand.clicks == []


def at(places: dict):
    """What is read at each point of the screen: {(x, y): Under}, nothing anywhere else."""
    return lambda reader, pid, x, y, **k: places.get((x, y), pointwords.Under())


def test_a_drag_is_judged_by_what_it_is_dropped_on(hand, monkeypatch):
    monkeypatch.setattr(pointwords, "under", at({(600.0, 400.0): pointwords.Under(words="Trash")}))

    ex = Executor(Reader(), DenyAll(), input_device=hand)
    onto_the_trash = ex.run(parse_line("drag #1 300 200 500 300"), whiteboard(), "en")
    elsewhere = ex.run(parse_line("drag #1 300 200 400 250"), whiteboard(), "en")

    assert onto_the_trash.status == REFUSED and elsewhere.status == DONE
    assert hand.drags == [(400.0, 300.0, 500.0, 350.0)]


@pytest.mark.parametrize("unknown", [pointwords.Under(readable=False), pointwords.Under(inside=False)])
def test_a_place_that_cannot_be_read_is_never_clicked_blind(hand, monkeypatch, unknown):
    monkeypatch.setattr(pointwords, "under", lambda reader, pid, x, y, **k: unknown)

    result = Executor(Reader(), DenyAll(), input_device=hand).run(parse_line("press #1 300 200"), whiteboard(), "en")

    assert result.status in (REFUSED, FAILED) and hand.clicks == []


def test_in_a_window_that_is_one_picture_an_icon_with_no_word_and_no_name_is_asked_about(hand, monkeypatch, seeing):
    snap = bare_window()
    picture = render(snap, pixels_for(snap))

    executor = Executor(PictureReader(snap), DenyAll(), read_point=lambda *_: pointwords.Under(), input_device=hand)
    result = executor.run(parse_line(f"press #{picture.element_id} 400 300"), snap, "en")

    assert result.status == REFUSED and hand.clicks == []


def page_with_names() -> Snapshot:
    """Place all named links away from the tested point."""
    app = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 7}
    binding = Binding("chess", (0,), "chess-page", "https://chess.example.org/")
    links = [Element(i, "AXLink", "link", f"Link {i}", frame=[10.0, 20.0 * i, 80.0, 18.0], handle=f"l{i}", in_web=True)
             for i in range(1, 12)]

    return Snapshot(app=app, window="Chess", binding=binding, elements=links)


def test_a_point_with_no_word_and_no_name_is_asked_about_whatever_accessibility_says_there(hand, monkeypatch, seeing):
    # The role accessibility reports is not proof that an unnamed place is a drawing: with nothing
    # the rules can read, they ask (documentation/DECISIONS.md, 2026-12-18).
    snap = page_with_names()
    picture = render(snap, pixels_for(snap))
    unnamed = SimpleNamespace(readable=True, inside=True, words="", role="AXGroup")
    executor = Executor(PictureReader(snap), DenyAll(), read_point=lambda *_: unnamed, input_device=hand)

    result = executor.run(parse_line(f"press #{picture.element_id} 400 300"), snap, "en")

    assert result.status == REFUSED and hand.clicks == []


def test_a_surface_is_never_acted_on_without_a_point(hand, monkeypatch, seeing):
    snap = bare_window()
    picture = render(snap, pixels_for(snap))

    for line in (f"press #{picture.element_id}", f"open #{picture.element_id}", f'type #{picture.element_id} "x"', f"drag #{picture.element_id} 40 0"):
        assert Executor(PictureReader(snap), AllowAll(), input_device=hand).run(
            parse_line(line), snap, "en").status == FAILED, line
    assert hand.clicks == []


def test_a_yes_is_not_worth_a_place_that_changed_while_the_question_was_asked(hand, monkeypatch):
    reads = iter([pointwords.Under(words="Delete draft"), pointwords.Under(words="Delete account")])
    monkeypatch.setattr(pointwords, "under", lambda reader, pid, x, y, **k: next(reads))

    result = Executor(Reader(), AllowAll(), input_device=hand).run(parse_line("press #1 300 200"), whiteboard(), "en")

    assert result.status == "stale" and hand.clicks == []


# ------------------------------------------------------------------------ the turn that looks
class Planner:
    cloud = True

    def __init__(self, replies):
        self.replies, self.turns, self.last = list(replies), [], Call()

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        self.turns.append({"picture": picture, "notes": list(notes or []), "history": list(history), "system": system,
                           "elements": [e.id for e in snap.elements]})
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class Hands:
    dry_run = False

    def __init__(self, pixels: WindowPixels) -> None:
        self.pixels = pixels
        self.stop, self.ran = StopFlag(), []

    def run(self, action: Action, snap: Snapshot, lang: str) -> Result:
        """Make the point action visible on the next verification read."""
        if action.start is not None:
            target = snap.get(action.target)
            assert target is not None and target.kind == surface.SURFACE_KIND
            point = ground.relative(target.frame, action.start)
            assert point.is_grounded and ground.screen(self.pixels.frame, point.point).is_grounded
            self.pixels.image = Image.new("RGB", (1600, 1200), "lightblue")

        self.ran.append(action.line())
        return Result(DONE, action.line())


def session_on(monkeypatch: pytest.MonkeyPatch, screen: Callable[[], Snapshot],
               replies: list[str]) -> tuple[Session, Planner]:
    """Give the session and its verification reads the same synthetic window."""
    monkeypatch.setattr(S, "watches", lambda: None)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    monkeypatch.setattr(S.vision, "augment", lambda snap, reader: 0)
    snapshot = screen()
    reader = PictureReader(snapshot)
    planner = Planner(replies)
    pixels = pixels_for(snapshot)
    session = Session(planner, Hands(pixels), reader, log=lambda *_: None)
    session.picture_request = picture_request(reader, pixels, look.is_enabled)
    return session, planner


def named_window() -> Snapshot:
    """Expose eleven controls before the window is pictured."""
    app = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 3}
    controls = [Element(i, "AXButton", "button", f"Control {i}", frame=[10.0 * i, 10.0, 30.0, 30.0], handle=f"b{i}")
                for i in range(1, 12)]

    return Snapshot(app=app, window="Notes", binding=Binding("notes"), elements=controls)


def test_a_window_that_names_its_controls_is_looked_at_only_when_the_planner_asks(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, named_window, ["look", "press #12 300 200\ndone"])

    report = session.handle("press the red icon", "en")

    assert [turn["picture"] is not None for turn in planner.turns] == [False, True]
    assert 12 not in planner.turns[0]["elements"] and 12 in planner.turns[1]["elements"]
    assert any("#12 " in note and "50 points" in note for note in planner.turns[1]["notes"])
    assert report.pictures == 1 and session.ex.ran == ["press #12 300 200"]


def test_a_surface_in_front_is_shown_on_the_first_turn_with_no_turn_spent_asking(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, whiteboard, ["press #1 300 200\ndone"])

    session.handle("delete the box that says Voz", "en")

    assert planner.turns[0]["picture"] is not None and len(planner.turns) == 1


def test_a_window_that_says_almost_nothing_is_shown_without_being_asked(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, bare_window, ["press #2 400 300\ndone"])

    session.handle("open settings", "en")

    assert planner.turns[0]["picture"] is not None


def test_with_looking_off_no_picture_is_ever_taken(monkeypatch):
    monkeypatch.setenv("FREEFALL_LOOK", "0")
    session, planner = session_on(monkeypatch, bare_window, ["look", "done"])

    report = session.handle("open settings", "en")

    assert all(turn["picture"] is None for turn in planner.turns) and report.pictures == 0
    assert session.ex.pixels.grabs == 0
    assert "turned off" in planner.turns[1]["history"][-1]


def test_a_request_worked_on_by_sight_alone_gets_the_short_instructions_and_only_what_the_picture_shows(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, whiteboard, ["press #1 300 200\ndone"])

    session.handle("press the black cross", "en", sight=True)

    turn = planner.turns[0]
    assert turn["system"] == look.sight_prompt() and "press #N x y" in turn["system"]
    assert turn["elements"] == [1] and turn["picture"] is not None


def test_without_sight_asked_the_planner_keeps_its_own_instructions_and_the_whole_read(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, whiteboard, ["press #1 300 200\ndone"])

    session.handle("draw a box", "en")

    assert planner.turns[0]["system"] is None and len(planner.turns[0]["elements"]) == 8


def test_a_planner_that_is_shown_the_window_is_not_also_given_the_words_read_from_it(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, bare_window, ["press #2 400 300\ndone"])
    read = []
    monkeypatch.setattr(S.vision, "augment", lambda snap, reader: read.append(snap) or 0)

    session.handle("open settings", "en")

    assert read == [] and planner.turns[0]["picture"] is not None


def test_with_looking_off_the_words_of_a_bare_window_are_still_read(monkeypatch):
    monkeypatch.setenv("FREEFALL_LOOK", "0")
    session, planner = session_on(monkeypatch, bare_window, ["done"])
    read = []
    monkeypatch.setattr(S.vision, "augment", lambda snap, reader: read.append(snap) or 0)
    monkeypatch.setattr(S.vision, "needed", lambda snap: True)

    session.handle("open settings", "en")

    assert len(read) == 1


def test_a_planner_told_only_the_names_of_controls_is_shown_no_picture(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, whiteboard, ["look", "done"])
    planner.sees_content = False

    report = session.handle("delete the box that says Voz", "en")

    assert all(turn["picture"] is None for turn in planner.turns) and report.pictures == 0
    assert session.ex.pixels.grabs == 0


def test_a_look_that_could_not_be_taken_is_told_as_such_and_not_as_attached(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, named_window, ["look", "look", "done"])
    session.ex.pixels.image = None

    session.handle("press the red icon", "en")

    told = [line for turn in planner.turns for line in turn["history"] if line.startswith("look")]
    assert session.ex.pixels.grabs == 1 and session.ex.pixels.reads == 0
    assert told and all("could not be pictured" in line for line in told)


def told_pictures(session, planner) -> list:
    told = []
    session.on_picture = lambda app, is_surface: told.append((app, is_surface, len(planner.turns)))
    return told


def test_a_surface_given_to_the_planner_is_told_once_before_the_planner_is_asked(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, whiteboard, ["press #1 300 200\ndone"])
    told = told_pictures(session, planner)

    report = session.handle("delete the box that says Voz", "en")

    assert told == [("Chrome", True, 0)] and report.pictures == 1


def test_each_picture_the_planner_asks_for_is_told_before_the_turn_that_is_given_it(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, named_window, ["look", "look", "done"])
    told = told_pictures(session, planner)

    report = session.handle("press the red icon", "en")

    assert told == [("Notes", False, 1), ("Notes", False, 2)] and report.pictures == 2
    assert [turn["picture"] is not None for turn in planner.turns] == [False, True, True]
    assert session.ex.pixels.grabs == session.picture_request.budget.taken == 2
    assert session.ex.pixels.reads == 4


def test_a_turn_by_sight_alone_is_told_like_any_other_picture(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, whiteboard, ["press #1 300 200\ndone"])
    told = told_pictures(session, planner)

    session.handle("press the black cross", "en", sight=True)

    assert told == [("Chrome", True, 0)]


def test_nothing_is_told_when_no_picture_is_taken(monkeypatch):
    monkeypatch.setenv("FREEFALL_LOOK", "0")
    session, planner = session_on(monkeypatch, bare_window, ["look", "done"])
    told = told_pictures(session, planner)

    session.handle("open settings", "en")

    assert told == []


def test_nothing_is_told_when_the_picture_could_not_be_taken(monkeypatch, seeing):
    session, planner = session_on(monkeypatch, named_window, ["look", "done"])
    session.ex.pixels.image = None
    told = told_pictures(session, planner)

    session.handle("press the red icon", "en")

    assert told == []


def test_a_double_click_on_a_named_control_is_judged_like_a_press():
    from runtime.safety import classify
    page = Snapshot(app={"name": "Mail", "bundle_id": "com.example.mail", "pid": 4}, window="New message", elements=[
        Element(1, "AXButton", "button", "Send", frame=[10.0, 10.0, 60.0, 30.0], handle="s"),
        Element(2, "AXRow", "row", "report.pdf", frame=[10.0, 60.0, 300.0, 20.0], handle="r")])

    assert classify(parse_line("open #1"), page).kind == "send"
    assert classify(parse_line("open #2"), page) is None
