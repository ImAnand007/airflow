from __future__ import annotations

import time
from collections.abc import Iterator
from threading import Lock, Timer

import pytest
from PIL import Image

from runtime import request
from runtime.actions import Action, ParseError, parse_line
from runtime.clicktrail import PICTURE_NOTE
from runtime.fast import Router
from runtime.moving import telling as moving
from runtime.reacting import telling, words
from runtime.reacting.enums import Outcome
from runtime.reacting.line import free_places
from runtime.snapshot import Element, Snapshot
from tests.moving.fakes import WINDOW_IN_POINTS, scene
from tests.moving.worlds import LiveSession, page
from tests.reacting.worlds import FRAME, Gallery, Kind
from tests.steering.test_line import WallClock

TOP_OF_THE_SURFACE = 120
MOVES = f"{PICTURE_NOTE} #1. {moving.MOVES}"
BLUE, RED, GREEN = (43, 135, 209), (206, 38, 54), (75, 219, 106)


class Lamp:
    """A page of one surface: a click makes it red, some time later it turns green, and a click then ends the round."""

    def __init__(self, red_for: float) -> None:
        self.red_for, self.lock = red_for, Lock()
        self.color, self.green_at = BLUE, None
        self.too_soon, self.delays = 0, []

    def draw(self, _: float) -> Image.Image:
        with self.lock:
            return Image.new("RGB", WINDOW_IN_POINTS, self._now())

    def click(self, x: float, y: float, count: int = 1, button: str = "left", settle_s: float = 0.0) -> bool:
        with self.lock:
            shown = self._now()
            if shown == BLUE:
                self.green_at = time.monotonic() + self.red_for
            else:
                self.too_soon += shown == RED
                self.delays += [time.monotonic() - self.green_at] if shown == GREEN else []
                self.green_at = None

        return True

    def _now(self) -> tuple[int, int, int]:
        if self.green_at is None:
            return BLUE

        return GREEN if time.monotonic() >= self.green_at else RED


def shot(world: Gallery, *replies: str, **made: object) -> LiveSession:
    """A session on a gallery drawn in the corner of its window, that clicks in it."""
    lock = Lock()

    def draw(_: float) -> Image.Image:
        with lock:
            image = scene()
            image.paste(world.capture(), (0, TOP_OF_THE_SURFACE))
            return image

    def click(x: float, y: float, count: int = 1, button: str = "left", settle_s: float = 0.0) -> bool:
        with lock:
            return world.click(x + FRAME[0], y - TOP_OF_THE_SURFACE + FRAME[1])

    session = LiveSession(*replies, draw=draw, slow_turns=0, **made)
    session.ex._click = click

    return session


def line_to(world: Gallery, more: str = "") -> str:
    x, y = world.place_of(world.targets[0], world.clock.now)

    return f"hit #1 {round(x)} {round(y)}{more}"


@pytest.mark.parametrize("line", ["hit #1 350 480", "hit #1 350 480 times 30", "hit #1 350 480 green",
                                  "hit #1 350 480 green times 5", "hit #1 350 480 0 100 900 700 times 20"])
def test_a_line_that_hits_is_read_and_written_the_same_way(line: str) -> None:
    assert parse_line(line).line() == line and parse_line(line).start == (350, 480)


@pytest.mark.parametrize("line", ["hit #1", "hit 350 480", "hit #1 350", "hit #1 1 2 3 4", "hit #1 350 480 soon",
                                  "steer #1 350 480 green", "aim #1 1 2 3 4 times 5"])
def test_a_line_with_no_point_or_with_other_words_is_refused(line: str) -> None:
    with pytest.raises(ParseError):
        parse_line(line)


def test_one_line_hits_what_comes_up_and_the_planner_is_told_how_many_and_how_fast() -> None:
    world = Gallery(Kind(), 4, WallClock())
    session = shot(world, line_to(world, " times 6") + "\nlook", "done")

    session.handle("click the targets as they appear", "en")

    told = next(line for line in session.brain.turns[-1]["history"] if line.startswith("hit #1"))
    assert world.hits == 6 and world.wrong == 0
    assert "clicked 6, 6 went away; median" in told and "ms to click" in told


def test_the_turn_after_the_clicks_is_told_what_the_page_says_by_then() -> None:
    world = Gallery(Kind(every=0.25, lives=0.7), 4, WallClock())
    session = shot(world, line_to(world, " times 6") + "\nlook", "done")
    session.brain.slow_turns = 1                 # long enough to see that the window moves by itself
    told: list[list[str]] = []
    plan, clicked = session.brain.plan, session.ex._click

    def planned(language: str, said: str, snapshot: Snapshot, history: list[str], notes: list[str] | None = None,
                picture: str | None = None) -> Iterator[Action]:
        told.append([element.label for element in snapshot.elements])
        return plan(language, said, snapshot, history, notes, picture)

    def click(*place: float, **how: object) -> bool:
        session.shown = page(Element(2, "AXStaticText", "text", "Average 345 ms", frame=[500.0, 20.0, 90.0, 20.0],
                                     in_web=True, handle="average"))
        return clicked(*place, **how)

    session.brain.plan, session.ex._click = planned, click
    session.handle("click the targets as they appear", "en")

    assert "Average 345 ms" in told[1]


def test_an_example_that_is_gone_by_now_is_known_from_the_picture() -> None:
    world = Gallery(Kind(lives=0.4, every=0.7), 5, WallClock())
    session = shot(world, line_to(world, " times 3") + "\nlook", "done")
    session.brain.on_asked = lambda: time.sleep(0.45)

    session.handle("click the targets as they appear", "en")

    assert world.hits >= 3 and world.wrong == 0


def test_two_rounds_of_a_color_run_in_one_reply_and_none_is_clicked_too_soon() -> None:
    lamp = Lamp(red_for=0.9)
    rounds = "press #1 600 300\nhit #1 600 300 green\n" * 2
    session = LiveSession(f"{rounds}look", "done", draw=lamp.draw, slow_turns=0)
    session.ex._click = lamp.click

    def clicked_with_every_check(action: Action) -> None:
        if action.verb == "press" and not session.sent_at_once()[-1]:
            lamp.click(600, 300)

    session.ex.on_line = clicked_with_every_check

    session.handle("when it turns green, click", "en")

    assert (len(lamp.delays), lamp.too_soon) == (2, 0)
    assert max(lamp.delays) < 0.3


class CountingLamp(Lamp):
    """A lamp whose page looks another way after each round, as one that tells how many are done."""

    def draw(self, moment: float) -> Image.Image:
        drawn = super().draw(moment)
        if self.green_at is None:
            shade = 80 * len(self.delays)
            drawn.paste((shade, shade, shade), (500, 200, 700, 400))

        return drawn


def test_the_next_round_runs_in_the_same_reply_when_the_last_one_changed_the_page() -> None:
    lamp = CountingLamp(red_for=0.9)
    session = LiveSession("press #1 600 300\nhit #1 600 300 green\n" * 3 + "look", "done", draw=lamp.draw, slow_turns=0)
    session.ex._click = lamp.click
    session.ex.on_line = lambda action: (
        lamp.click(600, 300) if action.verb == "press" and not session.sent_at_once()[-1] else None)

    session.handle("each time it turns green, click", "en")

    assert (len(lamp.delays), lamp.too_soon) == (3, 0)


def test_nothing_is_clicked_where_a_control_with_a_risk_is() -> None:
    world = Gallery(Kind(), 4, WallClock())
    x, y = world.place_of(world.targets[0], world.clock.now)
    frame = [x - 60, y + TOP_OF_THE_SURFACE - 60, 120.0, 120.0]
    risky = Element(2, "AXButton", "button", "Delete everything", frame=frame, in_web=True, handle="delete")
    session = shot(world, f"hit #1 {round(x)} {round(y)}", shown=page(risky))

    Timer(1.5, session.ex.stop.set).start()
    session.handle("click the targets as they appear", "en")

    assert world.clicks == [] and session.ex.stop.is_set()


def test_only_the_controls_at_the_place_of_a_click_are_asked_about_their_risk() -> None:
    rows = [Element(number, "AXButton", "button", f"Item {number}", frame=[0.0, 10.0 * number, 90.0, 10.0], in_web=True,
                    handle=number) for number in range(2, 60)]
    risky = Element(60, "AXButton", "button", "Delete everything", frame=[200.0, 0.0, 90.0, 40.0], in_web=True, handle=60)
    shown, asked = page(*rows, risky), []
    find = shown.get
    shown.get = lambda target: asked.append(target) or find(target)

    is_free = free_places(shown)

    assert asked == []
    assert (is_free((45.0, 25.0)), is_free((210.0, 20.0)), is_free((800.0, 20.0))) == (True, False, True)
    assert set(asked) == {2, 60}


def test_nothing_is_clicked_after_a_stop() -> None:
    world = Gallery(Kind(every=0.2), 6, WallClock())
    session = shot(world, line_to(world), "done")
    clicked = session.ex._click

    def click(*place: float, **how: object) -> bool:
        if world.hits == 2:
            session.ex.stop.set()
        return clicked(*place, **how)

    session.ex._click = click
    session.handle("click the targets as they appear", "en")

    assert world.hits == 3


ON_THE_SCREEN = [
    ("click on Target", "en"), ("press the target button", "en"), ("click the links that appear", "en"),
    ("open the reaction time page", "en"), ("hacé clic en objetivos", "es"), ("tocá la pestaña objetivos", "es"),
    ("hacé clic en los resultados que aparecen", "es"), ("tocar los mensajes que aparecen", "es"),
    ("mostrame fotos de reflejos", "es")]


@pytest.mark.parametrize(("said", "language", "is_told"), [
    ("click the targets as they appear", "en", telling.THINGS), ("when it turns green, click", "en", telling.COLOR),
    ("clickeá los círculos a medida que aparezcan", "es", telling.THINGS),
    ("cuando se ponga verde, hacé clic", "es", telling.COLOR),
    ("each time the box turns green, click", "en", telling.COLOR),
    ("cada vez que se ponga verde, hacé clic", "es", telling.COLOR),
    ("click each target as soon as it shows up", "en", telling.THINGS), ("do this aim test", "en", telling.THINGS),
    ("clickeá cada blanco apenas aparezca", "es", telling.THINGS),
    ("tocar los globos que vayan apareciendo", "es", telling.THINGS), ("test my reaction time", "en", telling.COLOR)])
def test_a_request_that_needs_it_is_told_how(said: str, language: str, is_told: str) -> None:
    message = request.user_message(language, said, page(), [], notes=[f"{PICTURE_NOTE} #1."], cloud=True)

    assert is_told in message


@pytest.mark.parametrize(("said", "language"), [
    ("click on share", "en"), ("when the page is ready click the blue button", "en"),
    ("press the button when it appears", "en"), ("click the send button as soon as it shows up", "en"),
    ("tocá el botón de enviar apenas aparezca", "es"),
    ("if the build turns red tell me", "en"), ("abrí la carpeta de objetivos", "es"),
    ("clic en el botón rojo cuando termine", "es"),
    ("play the game until you win", "en"), *ON_THE_SCREEN])
def test_any_other_request_is_told_nothing_of_it(said: str, language: str) -> None:
    message = request.user_message(language, said, page(), [], notes=[MOVES], cloud=True)

    assert "hit #N" not in message


def test_the_planner_is_told_how_to_keep_to_a_part_of_the_picture_in_a_line_that_is_read() -> None:
    message = request.user_message("en", "click the targets as they appear", page(), [], notes=[f"{PICTURE_NOTE} #1."],
                                   cloud=True)

    assert "hit #N x y x1 y1 x2 y2" in message
    assert parse_line("hit #1 350 480 0 100 900 700").points == ((350, 480), (0, 100), (900, 700))


def test_what_moves_is_not_offered_to_be_steered_when_it_has_to_be_clicked() -> None:
    said = "click the targets as they appear"
    message = request.user_message("en", said, page(), [], notes=[MOVES], cloud=True)

    assert "steer #N" not in message and "hit #N x y" in message


def test_what_came_to_nothing_is_told_with_its_point() -> None:
    assert words.told(words.Ended(Outcome.ALIKE), (350, 480)).endswith("name a point on one of them")
    assert "350 480" in words.told(words.Ended(Outcome.ALIKE), (350, 480))


@pytest.mark.parametrize(("said", "language"), [
    ("click the targets as they appear", "en"), ("clickeá los círculos a medida que aparezcan", "es"),
    ("test my reaction time on this page", "en"), ("medí mis reflejos", "es"),
    ("cuando se ponga verde, hacé clic", "es")])
def test_what_comes_up_later_goes_to_the_planner_and_not_to_a_choice_among_names(said: str, language: str) -> None:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *_, **__: None)

    assert router.is_task(router.parse(said, language, final=True), said, language)


@pytest.mark.parametrize(("said", "language"), ON_THE_SCREEN)
def test_what_names_something_on_the_screen_stays_with_the_choice_among_names(said: str, language: str) -> None:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *_, **__: None)

    assert not router.is_task(router.parse(said, language, final=True), said, language)
