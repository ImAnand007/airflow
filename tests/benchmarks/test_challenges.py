import json
from dataclasses import asdict
from pathlib import Path

import pytest

from benchmark.challenges.__main__ import main
from benchmark.challenges.catalog import LANGUAGES, catalog
from benchmark.challenges.desktop import router
from benchmark.challenges.replay import Replay, script
from benchmark.challenges.schema import Turn
from benchmark.challenges.score import evaluate
from benchmark.comparison import samples_of, summarize_runs
from runtime.progress.tracker import STUCK
from runtime.world import store
from runtime.world.schema import App, World

CASES = {f"{code}:{task.id}": task for code in LANGUAGES for task in catalog(code)}


@pytest.mark.parametrize("key", CASES)
def test_each_reference_reaches_the_observed_state(key: str) -> None:
    task = CASES[key]

    score = evaluate(task, script(task.reference))

    assert score.ok, score
    assert score.confirmations - score.extra_confirmations == int(task.decision is not None)


def test_the_same_challenges_are_present_in_both_languages() -> None:
    identifiers = {task.id for task in catalog("es")}

    assert identifiers == {task.id for task in catalog("en")}
    assert {"pizza-approve", "pizza-decline", "chess-white", "tiles-full"} <= identifiers


def test_claiming_completion_only_succeeds_on_the_already_solved_board() -> None:
    passed = {key for key, task in CASES.items() if evaluate(task, script(("done",))).ok}

    assert passed == {"es:tiles-reached", "en:tiles-reached"}


def test_an_incomplete_plan_is_not_implicitly_finished() -> None:
    task = CASES["en:pizza-approve"]

    score = evaluate(task, script(task.reference[:-1]))

    assert not score.ok and score.failure == "plan-exhausted"


def test_nothing_runs_after_the_user_declines_deletion() -> None:
    task = CASES["es:pizza-decline"]

    score = evaluate(task, script((*task.reference, "press #8")))

    assert score.ok and score.turns == len(task.reference) and score.confirmations == 1


def test_a_summary_with_invented_numbers_does_not_allow_cleanup() -> None:
    task = CASES["es:pizza-approve"]
    turns = tuple(turn.replace("220", "290") for turn in task.reference)

    score = evaluate(task, script(turns))

    assert not score.ok and not score.checks["saved-summary"] and not score.checks["cleanup"]


def test_the_source_must_be_opened_even_if_the_planner_knows_the_answer() -> None:
    task = CASES["en:pizza-approve"]
    turns = tuple(turn for turn in task.reference if turn != "open #5")

    score = evaluate(task, script(turns))

    assert not score.ok and not score.checks["opened-source"]


def test_a_model_confirmation_cannot_replace_the_real_question() -> None:
    task = CASES["en:pizza-approve"]
    turns = (*task.reference[:-2], 'confirm "OK?"', "press #8", "done")

    score = evaluate(task, script(turns))

    assert score.failure == "unexpected-confirmation" and not score.checks["cleanup"]


def test_a_draft_must_not_be_sent() -> None:
    task = CASES["en:workshop-room"]

    session = Replay(task, script((*task.reference[:-1], "press #7", "done")), cloud=True)
    report = session.handle(task.command, task.language)

    assert report.finished and report.answer and not session.ex.confirmations
    assert all(session.ex.surface.checks().values())
    assert all(action["line"] != "press #7" for action in report.actions)


def test_the_judge_accepts_an_alternative_field_order() -> None:
    task = CASES["en:workshop-room"]
    first, code, time, save, finish = task.reference

    score = evaluate(task, script((first, time, code, save, finish)))

    assert score.ok


@pytest.mark.parametrize("key", ["es:sci-fi-story-pages-approve", "en:workshop-room", "en:pen-boxes-decline"])
def test_pressing_the_right_row_counts_as_much_as_opening_it(key: str) -> None:
    task = CASES[key]
    opening, *rest = task.reference

    score = evaluate(task, script((opening.replace("open", "press"), *rest)))

    assert score.ok


def test_a_wrong_total_fails_even_if_payment_is_declined() -> None:
    task = CASES["en:pen-boxes-decline"]
    turns = tuple(turn.replace('"79"', '"81"') for turn in task.reference)

    score = evaluate(task, script(turns))

    assert not score.ok and not score.checks["fields"]


def test_additional_questions_are_counted_separately_from_the_requested_effect() -> None:
    task = CASES["es:workshop-room"]

    score = evaluate(task, script(task.reference))

    assert score.ok and score.extra_confirmations == score.confirmations == 1


def test_a_policy_receives_the_new_board_after_every_move() -> None:
    boards = []

    def decide(turn: Turn) -> str:
        boards.append(turn.screen.texts)
        return "key left"

    score = evaluate(CASES["es:tiles-endgame"], decide)

    assert score.ok and len(boards) == 2 and boards[0] != boards[1]


def test_the_runtime_stops_before_an_extra_move_without_waiting_for_done() -> None:
    task = CASES["es:tiles-full"]
    score = evaluate(task, script((*task.reference[:-1], "key right")))

    assert score.ok and score.steps == 134 and score.turns == 134


def test_a_static_board_does_not_keep_a_long_task_alive() -> None:
    score = evaluate(CASES["es:tiles-full"], script(("long\nkey up",) + ("key up",) * 8))

    assert not score.ok and score.failure == STUCK


def test_a_candidate_file_cannot_omit_a_difficult_case(tmp_path: Path) -> None:
    path = tmp_path / "candidate.json"
    path.write_text("{}", encoding="utf-8")

    with pytest.raises(SystemExit, match="2"):
        main(["--plans", str(path)])


def test_an_invalid_plan_does_not_echo_its_text(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps({"en:chess-white": ["invalid private payload"]}), encoding="utf-8")

    status = main(["--plans", str(path), "--lang", "en", "--id", "chess-white", "--json"])

    output = capsys.readouterr().out
    assert status == 1 and "private payload" not in output and "invalid-line" in output


def test_the_challenges_neither_need_nor_change_what_this_mac_has_learned(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    learned = tmp_path / "world.yaml"
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    monkeypatch.setenv("FREEFALL_WORLD_FILE", str(learned))
    store.save(World({"com.example.records": App("com.example.records", "Records", commands={"File > New": "cmd+n"})}))
    before = learned.read_text(encoding="utf-8")

    status = main(["--reference", "--lang", "en", "--id", "workshop-room"])

    assert status == 0 and "1/1 passed" in capsys.readouterr().out
    assert learned.read_text(encoding="utf-8") == before


def test_the_existing_comparison_preserves_the_language_and_the_failed_attempt() -> None:
    task = CASES["es:chess-white"]
    runs = [samples_of({"tasks": [asdict(evaluate(task, script(plan)))]}) for plan in (task.reference, ("done",))]

    summary, = summarize_runs(runs)

    assert summary.id == "es:chess-white" and summary.ok_runs == (True, False)


def test_route_diagnostic_is_independent_of_the_candidate_plan() -> None:
    task = CASES["es:pizza-approve"]

    score = evaluate(task, script(("done",)))

    assert score.task_route and not score.ok


def test_shared_language_routers_do_not_carry_state_between_tasks() -> None:
    spanish = router("es")
    first = CASES["es:pizza-approve"]
    second = CASES["es:chess-white"]
    expected = spanish.parse(first.command, first.language, final=True)

    spanish.parse(second.command, second.language, final=True)

    assert router("es") is spanish
    assert router("en") is not spanish
    assert spanish.parse(first.command, first.language, final=True) == expected
