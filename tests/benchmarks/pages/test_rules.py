import json

import pytest

from benchmark.pages.enums import State
from benchmark.pages.scoring import parse_title
from tests.support.pages import Evaluate

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
CASTLING_AND_PINS = "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1"
EN_PASSANT_AND_CHECKS = "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1"


@pytest.mark.parametrize(("position", "depth", "lines"), [(START, 3, 8902), (CASTLING_AND_PINS, 2, 2039),
                                                          (EN_PASSANT_AND_CHECKS, 3, 2812)])
def test_chess_allows_every_legal_move_and_no_other(evaluate: Evaluate, position: str, depth: int, lines: int) -> None:
    counted = evaluate(f"""(() => {{
      const {{ code }} = loadPage(SCRIPTS.chess, "", ["parseFen", "legalMoves", "play"]);
      const count = (position, depth) => depth === 0 ? 1 : code.legalMoves(position)
        .reduce((total, move) => total + count(code.play(position, move), depth - 1), 0);
      return count(code.parseFen({json.dumps(position)}), {depth});
    }})()""")

    assert counted == lines


@pytest.mark.parametrize(("position", "state"), [
    ("rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 0 1", State.LOST),
    ("R5k1/5ppp/8/8/8/8/8/6K1 b - - 0 1", State.WON), ("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", State.DRAW),
    ("8/8/4k3/8/8/3NK3/8/8 w - - 0 1", State.DRAW), (START, State.PLAYING)])
def test_chess_knows_how_a_game_ended(evaluate: Evaluate, position: str, state: State) -> None:
    ended = evaluate(f"""(() => {{
      const {{ code }} = loadPage(SCRIPTS.chess, "", ["parseFen", "outcome"]);
      return code.outcome(code.parseFen({json.dumps(position)}), 1);
    }})()""")

    assert ended == state


@pytest.mark.parametrize("size", [4, 6, 9])
def test_every_sudoku_has_one_solution(evaluate: Evaluate, size: int) -> None:
    amounts = evaluate(f"""(() => {{
      const {{ code }} = loadPage(SCRIPTS.sudoku, "", ["makePuzzle", "solutions"]);
      const puzzles = Array.from({{ length: 12 }}, (_, seed) => code.makePuzzle(seed, {size}));
      return puzzles.map(({{ givens }}) => code.solutions(givens, {size}, 2).length);
    }})()""")

    assert amounts == [1] * 12


@pytest.mark.parametrize("level", [1, 2, 3])
def test_no_minefield_needs_a_guess_wherever_it_is_opened(evaluate: Evaluate, level: int) -> None:
    unsolvable = evaluate(f"""(() => {{
      const {{ code }} = loadPage(SCRIPTS.mines, "", ["LEVELS", "makeRandom", "placeMines", "isSolvable"]);
      const level = code.LEVELS[{level}];
      const cells = Array.from({{ length: level.size ** 2 }}, (_, cell) => cell);
      const place = (seed, first) => code.placeMines(code.makeRandom(seed * 1000 + first), first, level);
      return [1, 2, 3].flatMap((seed) => cells.filter((first) =>
        !code.isSolvable(place(seed, first), first, level.size)));
    }})()""")

    assert unsolvable == []


def test_the_clock_runs_from_the_first_input_to_the_end(evaluate: Evaluate) -> None:
    waiting, playing, ended = map(parse_title, evaluate("""(() => {
      const { page, hands } = visit(SCRIPTS.slide, { search: "?seed=1" }, []);
      const titles = [hands.title()];
      hands.document.send(hands.document.app, "pointerdown");
      hands.wait(10000);
      hands.document.send(hands.document.app, "keydown", { key: "ArrowLeft" });
      hands.document.send(hands.document.app, "keydown", { key: "ArrowRight" });
      titles.push(hands.title());
      playSlide(hands);
      hands.wait(60000);
      hands.key("ArrowLeft");
      return [...titles, hands.title()];
    })()"""))

    assert waiting.seconds == 0
    assert playing.seconds == 10
    assert ended.state == State.WON and 10 < ended.seconds < 20


def test_a_modifier_alone_does_not_start_the_clock(evaluate: Evaluate) -> None:
    title = evaluate("""(() => {
      const { hands } = visit(SCRIPTS.connect, { search: "?seed=1" });
      hands.document.send(hands.document.app, "keydown", { key: "Meta" });
      hands.wait(9000);
      hands.press("Drop in column 1");
      return hands.title();
    })()""")

    assert parse_title(title).seconds == 0


def test_a_new_game_keeps_the_clock_and_the_moves(evaluate: Evaluate) -> None:
    lost, restarted = map(parse_title, evaluate("""(() => {
      const { hands } = visit(SCRIPTS.connect, { search: "?seed=1" });
      repeatWhilePlaying(hands, () => { CLUMSY.connect(hands); hands.wait(REPLY_WAIT_IN_MILLISECONDS); });
      const lost = hands.title();
      hands.wait(5000);
      hands.press("New game");
      return [lost, hands.title()];
    })()"""))

    assert (lost.state, restarted.state) == (State.LOST, State.PLAYING)
    assert restarted.moves == lost.moves and restarted.seconds > lost.seconds + 5


def test_a_mistake_can_be_repaired(evaluate: Evaluate) -> None:
    title = evaluate("""(() => {
      const { hands } = visit(SCRIPTS.files, { search: "?seed=1&lang=en" });
      spoilFiles(hands, { language: "en" });
      hands.press("Undo");
      playFiles(hands, {}, { language: "en", seed: "1" });
      return hands.title();
    })()""")

    assert parse_title(title).state == State.DONE


def test_the_opponent_waits_before_it_answers(evaluate: Evaluate) -> None:
    before, after = evaluate("""(() => {
      const { hands } = visit(SCRIPTS.tictactoe, { search: "?seed=1&lang=en" });
      const count = () => hands.read(["BUTTON"], /, O$/).length;
      hands.press("row 1, column 1, empty");
      hands.wait(500);
      const early = count();
      hands.wait(200);
      return [early, count()];
    })()""")

    assert (before, after) == (0, 1)


@pytest.mark.parametrize(("page", "canvases"), [("slide", 1), ("memory", 16)])
def test_the_pages_for_sight_give_no_name_to_what_they_draw(evaluate: Evaluate, page: str, canvases: int) -> None:
    named = evaluate(f"""(() => {{
      const {{ hands }} = visit(SCRIPTS.{page}, {{ search: "?seed=1&lang=en" }});
      return hands.document.app.descendants().filter((one) => one.nodeName === "CANVAS")
        .map((one) => one.getAttribute("aria-label") ?? one.textContent);
    }})()""")

    assert named == [""] * canvases
