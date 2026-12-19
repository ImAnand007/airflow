from runtime.fast import BRAIN, READY, Step
from runtime.live import LiveCommand
from runtime.reconcile import FiredClauses, Reconciliation, reconcile

NOTES = 'open_app "Notes"'
MAPS = 'open_app "Maps"'


def _step(index: int, status: str, line: str | None, text: str, repeat: bool = False) -> Step:
    return Step(index, "other", status, line, text, repeat=repeat)


def _fired(lines: dict[int, str], texts: dict[int, str] | None = None,
           acted: dict[int, bool] | None = None) -> FiredClauses:
    return FiredClauses(lines, texts or {index: "" for index in lines}, acted or {})


class _RecordingRevision:
    def __init__(self) -> None:
        self.changes: list[int | None] = []

    def change(self, clause: int | None = None) -> None:
        self.changes.append(clause)


def _command(fired: dict[int, str], texts: dict[int, str], acted: dict[int, bool]) -> LiveCommand:
    command = object.__new__(LiveCommand)
    command.fired = fired
    command.fired_text = texts
    command.acted = acted
    command.halted = ""
    command.revision = _RecordingRevision()
    return command


def test_no_fired_clause_has_no_misfire() -> None:
    steps = [_step(0, READY, MAPS, "open maps")]

    result = reconcile(steps, _fired({}))

    assert result == Reconciliation(())
    assert result.misfires == () and result.released_clause is None and not result.should_halt


def test_an_unchanged_rule_clause_has_no_misfire() -> None:
    steps = [_step(0, READY, NOTES, "open notes")]

    result = reconcile(steps, _fired({0: NOTES}, {0: "open notes"}))

    assert result == Reconciliation(())


def test_a_changed_last_rule_clause_is_released() -> None:
    steps = [_step(0, READY, MAPS, "open maps")]

    result = reconcile(steps, _fired({0: NOTES}, {0: "open notes"}))

    assert result.misfires == (NOTES,)
    assert result.released_clause == 0 and not result.should_halt


def test_a_changed_rule_clause_halts_when_a_later_clause_was_fired() -> None:
    steps = [_step(0, READY, MAPS, "open maps"), _step(1, READY, NOTES, "open notes")]

    result = reconcile(steps, _fired({0: NOTES, 1: NOTES}, {0: "open notes", 1: "open notes"}))

    assert result.misfires == (NOTES,)
    assert result.released_clause is None and result.should_halt


def test_a_changed_rule_clause_not_in_the_final_steps_halts() -> None:
    steps = [_step(1, READY, MAPS, "open maps")]

    result = reconcile(steps, _fired({0: NOTES}, {0: "open notes"}))

    assert result.misfires == (NOTES,)
    assert result.released_clause is None and result.should_halt


def test_the_first_changed_clause_in_index_order_decides_the_outcome() -> None:
    steps = [_step(0, READY, NOTES, "open notes"), _step(1, READY, MAPS, "open maps"),
             _step(2, READY, NOTES, "open notes")]
    lines = {2: MAPS, 1: NOTES, 0: NOTES}

    result = reconcile(steps, _fired(lines, {index: "old words" for index in lines}))

    assert result.misfires == (NOTES,)
    assert result.released_clause is None and result.should_halt


def test_a_brain_clause_with_the_same_folded_words_has_no_misfire() -> None:
    steps = [_step(0, BRAIN, None, "Abrí Notas")]

    result = reconcile(steps, _fired({0: "@brain"}, {0: "abri notas"}, {0: True}))

    assert result == Reconciliation(())


def test_a_brain_clause_whose_words_changed_halts_when_the_brain_acted() -> None:
    steps = [_step(0, BRAIN, None, "type maps")]

    result = reconcile(steps, _fired({0: "@brain"}, {0: "type notes"}, {0: True}))

    assert result.misfires == ("@brain type notes",)
    assert result.released_clause is None and result.should_halt


def test_a_brain_clause_whose_words_changed_is_released_when_it_did_nothing() -> None:
    steps = [_step(0, BRAIN, None, "type maps")]

    result = reconcile(steps, _fired({0: "@brain"}, {0: "type notes"}, {0: False}))

    assert result.misfires == ("@brain type notes",)
    assert result.released_clause == 0 and not result.should_halt


def test_a_brain_clause_that_did_nothing_halts_when_a_later_clause_was_fired() -> None:
    steps = [_step(0, BRAIN, None, "type maps"), _step(1, READY, NOTES, "open notes")]

    result = reconcile(steps, _fired({0: "@brain", 1: NOTES}, {0: "type notes", 1: "open notes"}, {0: False}))

    assert result.misfires == ("@brain type notes",)
    assert result.released_clause is None and result.should_halt


def test_a_repeated_clause_is_released_when_it_is_the_latest_fired_clause() -> None:
    steps = [_step(0, READY, NOTES, "open notes", repeat=True)]

    result = reconcile(steps, _fired({0: NOTES}, {0: "open notes"}))

    assert result.misfires == (NOTES,)
    assert result.released_clause == 0 and not result.should_halt


def test_a_repeated_clause_halts_when_a_later_clause_was_fired() -> None:
    steps = [_step(0, READY, NOTES, "open notes", repeat=True), _step(1, READY, MAPS, "open maps")]

    result = reconcile(steps, _fired({0: NOTES, 1: MAPS}, {0: "open notes", 1: "open maps"}))

    assert result.misfires == (NOTES,)
    assert result.released_clause is None and result.should_halt


def test_reconcile_does_not_mutate_the_fired_clauses() -> None:
    steps = [_step(0, READY, MAPS, "open maps")]
    lines, texts, acted = {0: NOTES}, {0: "open notes"}, {0: True}
    before = (dict(lines), dict(texts), dict(acted))

    reconcile(steps, FiredClauses(lines, texts, acted))

    assert (lines, texts, acted) == before
    assert steps[0].line == MAPS and steps[0].text == "open maps"


def test_released_clause_is_removed_and_the_clause_revision_changes() -> None:
    steps = [_step(0, READY, MAPS, "open maps")]
    command = _command({0: NOTES}, {0: "open notes"}, {})

    misfires = command._reconcile(steps)

    assert misfires == [NOTES] and command.fired == {}
    assert command.revision.changes == [0] and command.halted == ""


def test_halted_clause_stays_fired_and_the_whole_revision_changes() -> None:
    steps = [_step(0, READY, MAPS, "open maps"), _step(1, READY, NOTES, "open notes")]
    command = _command({0: NOTES, 1: NOTES}, {0: "open notes", 1: "open notes"}, {})

    misfires = command._reconcile(steps)

    assert misfires == [NOTES] and command.fired == {0: NOTES, 1: NOTES}
    assert command.revision.changes == [None]
    assert command.halted == "the words changed after part of the command had been carried out"
