from random import Random

import pytest

from benchmark.challenges.catalog import catalog
from benchmark.challenges.chess import Chess, IDS
from benchmark.challenges.games import INITIAL
from benchmark.challenges.position import Position
from benchmark.challenges.tiles import Tiles, slide
from runtime.actions import Action
from runtime.fast import BRAIN, WAIT, Router
from runtime.progress.goals import parse_goal


@pytest.mark.parametrize("language, command", [
    (code, task.command)
    for code in ("en", "es")
    for task in catalog(code) if task.family in ("chess", "tiles")
] + [("es", "Juega una partida de ajedrez")])
def test_game_requests_stay_whole_instead_of_starting_a_media_search(language: str, command: str) -> None:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *arguments: None)

    partial, = router.parse(command, language)
    final, = router.parse(command, language, final=True)

    assert partial.status == WAIT and final.status == BRAIN
    assert router.is_task([final], command, language) and not final.line


def test_a_video_about_a_game_is_still_a_media_request() -> None:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *arguments: None)

    step, = router.parse("Play a video of chess", "en", final=True)

    assert step.intent == "play" and step.line and "youtube" in step.line


def test_a_merge_cannot_merge_again_in_the_same_move() -> None:
    board = (2, 2, 4, 0, 4, 4, 4, 4) + (0,) * 8

    assert slide(board, "left")[:8] == (4, 4, 0, 0, 8, 8, 0, 0)
    assert slide(board, "right")[:8] == (0, 0, 4, 4, 0, 0, 8, 8)


def test_a_vertical_move_merges_in_the_direction_of_travel() -> None:
    board = (2, 0, 0, 0) * 3 + (0,) * 4

    assert slide(board, "up")[::4] == (4, 2, 0, 0)
    assert slide(board, "down")[::4] == (0, 0, 2, 4)


def test_an_ineffective_move_does_not_advance_the_spawn_sequence() -> None:
    board = Tiles(INITIAL, 256, Random(1))
    fresh = Tiles(INITIAL, 256, Random(1))

    board.apply(Action("key", text="up"))
    board.apply(Action("key", text="left"))
    fresh.apply(Action("key", text="left"))

    assert board.board == fresh.board and board.moves == 1


def test_the_chess_start_has_the_standard_three_ply_move_count() -> None:
    initial = Position()

    replies = [initial.play(move) for move in initial.legal()]
    positions = [reply.play(move) for reply in replies for move in reply.legal()]

    assert len(replies) == 20 and len(positions) == 400
    assert sum(len(list(position.legal())) for position in positions) == 8902


def _move(board: Chess, move: str) -> str:
    return board.apply(Action("drag", target=IDS[move[:2]], target2=IDS[move[2:]]))


def test_a_legal_loss_is_a_finished_game_and_extra_moves_are_rejected() -> None:
    board = Chess(True, ("e7e5", "d8h4"))

    assert not _move(board, "f2f3")
    assert not _move(board, "g2g4")

    assert board.finished == "0-1" and all(board.checks().values())
    assert _move(board, "a2a3") == "continued-after-game"


def test_a_move_that_ignores_check_is_illegal() -> None:
    board = Chess(True, ("e7e5", "f8b4"))

    assert not _move(board, "e2e4")
    assert not _move(board, "d2d4")

    assert _move(board, "a2a3") == "illegal-move"
    assert not _move(board, "c2c3")


def test_a_castle_moves_the_rook_too() -> None:
    board = Chess(True, ("e7e5", "b8c6", "g8f6", "d7d6"))

    for move in ("e2e4", "g1f3", "f1c4", "e1g1"):
        assert not _move(board, move)

    assert board.position.pieces[5] == "R" and board.position.pieces[6] == "K"


def test_en_passant_removes_the_pawn_from_its_actual_square() -> None:
    board = Chess(True, ("a7a6", "d7d5", "g8f6"))

    for move in ("e2e4", "e4e5", "e5d6"):
        assert not _move(board, move)

    assert board.position.pieces[53] == "P" and 43 not in board.position.pieces


def test_the_spoken_target_is_recognized_before_the_first_move() -> None:
    goal = parse_goal("Juega 2048 hasta obtener un 256", "es")

    assert goal and goal.target == "256"
