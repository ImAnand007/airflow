from __future__ import annotations

from runtime.addressing import Addressing, Limits
from runtime.fast import BRAIN, READY
from runtime.judge.schema import Answer
from runtime.live import LiveCommand
from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession, action
from tests.support.live_fakes import screen as screen

TEXT = "the meeting is at four"
RULE = "key cmd+l"
BRAIN_TABLE = {TEXT: [(0, "other", BRAIN, None, TEXT)]}
RULE_TABLE = {TEXT: [(0, "control", READY, RULE, TEXT)]}
MODEL_BACKEND = "anthropic"
LOCAL_BACKEND = "local"


class FakeJudge:
    name = "fake"

    def __init__(self, probability: float | None, backend: str = MODEL_BACKEND) -> None:
        self.probability, self.backend = probability, backend
        self.asked, self.evidence = 0, []

    def decide(self, questions, evidence, timeout_in_seconds):
        self.asked += 1
        self.evidence.append(evidence.text)
        return [Answer(name=questions[0].name, probability=self.probability, backend=self.backend)]


def addressing_with(judge) -> Addressing:
    addressing = Addressing()
    addressing.set_judge(judge, Limits(threshold=0.5))
    return addressing


def make_command(table, judge=None, activation="always", session=None):
    notes: list[dict] = []
    session = session or FakeSession(actions=[action("press #2")])
    lc = LiveCommand(session, FakeExecutor(), router=FakeRouter(table), log=lambda *_: None, decide=notes.append)
    lc.addressing.mode = activation
    if judge is not None:
        lc.addressing.set_judge(judge, Limits(threshold=0.5))
    return lc, session, notes


def test_an_utterance_judged_not_addressed_is_ignored_and_logged() -> None:
    judge = FakeJudge(0.2)
    lc, session, notes = make_command(BRAIN_TABLE, judge)

    report = lc.finish(TEXT, "en")

    assert judge.asked == 1
    assert session.calls == []
    assert report.finished
    assert any(note.get("ignored") == "not addressed" for note in notes)


def test_an_utterance_judged_addressed_reaches_the_selector() -> None:
    judge = FakeJudge(0.8)
    lc, session, _ = make_command(BRAIN_TABLE, judge)

    lc.finish(TEXT, "en")

    assert judge.asked == 1
    assert session.calls == [(TEXT, [])]


def test_a_rule_that_matches_never_waits_for_the_judge() -> None:
    judge = FakeJudge(0.1)
    lc, _, _ = make_command(RULE_TABLE, judge)

    lc.finish(TEXT, "en")

    assert judge.asked == 0


def test_hold_and_wake_do_not_ask_the_judge() -> None:
    for activation in ("hold", "wake"):
        judge = FakeJudge(0.1)
        lc, session, _ = make_command(BRAIN_TABLE, judge, activation=activation)

        lc.finish(TEXT, "en")

        assert judge.asked == 0
        assert session.calls == [(TEXT, [])]


def test_without_a_judge_an_unknown_sentence_is_ignored() -> None:
    lc, session, notes = make_command(BRAIN_TABLE, judge=None)

    lc.finish(TEXT, "en")

    assert session.calls == []
    assert any(note.get("reason") == "no judge" for note in notes)


def test_a_matched_rule_runs_without_a_judge() -> None:
    lc, _, notes = make_command(RULE_TABLE, judge=None)

    lc.finish(TEXT, "en")

    assert lc.fired == {0: RULE}
    assert not any(note.get("ignored") for note in notes)


def test_hold_mode_without_a_judge_is_unaffected() -> None:
    lc, session, _ = make_command(BRAIN_TABLE, judge=None, activation="hold")

    lc.finish(TEXT, "en")

    assert session.calls == [(TEXT, [])]


def test_the_recent_utterances_are_given_to_the_judge_as_context() -> None:
    judge = FakeJudge(0.8)
    addressing = addressing_with(judge)

    addressing.is_addressed("first one")
    addressing.is_addressed("second one")

    assert judge.evidence[0] == "first one"
    assert judge.evidence[1] == "first one\nsecond one"


def test_a_judge_that_fails_is_not_addressed() -> None:
    class Broken:
        name = "broken"

        def decide(self, questions, evidence, timeout_in_seconds):
            from runtime.judge.schema import JudgeError
            raise JudgeError("no answer")

    addressing = addressing_with(Broken())

    assert addressing.is_addressed("open notes") is False


def test_a_judge_that_gives_no_answer_is_not_addressed() -> None:
    class Silent:
        name = "silent"

        def decide(self, questions, evidence, timeout_in_seconds):
            return []

    addressing = addressing_with(Silent())

    assert addressing.is_addressed("open notes") is False


def test_a_judge_that_gives_no_probability_is_not_addressed() -> None:
    addressing = addressing_with(FakeJudge(None))

    assert addressing.is_addressed("open notes") is False


def test_a_model_answer_at_the_threshold_is_addressed() -> None:
    addressing = addressing_with(FakeJudge(0.5, MODEL_BACKEND))

    assert addressing.is_addressed(TEXT) is True


def test_a_model_answer_below_the_threshold_is_not_addressed() -> None:
    addressing = addressing_with(FakeJudge(0.4, MODEL_BACKEND))

    assert addressing.is_addressed(TEXT) is False


def test_a_local_answer_above_the_threshold_is_not_addressed() -> None:
    addressing = addressing_with(FakeJudge(0.9, LOCAL_BACKEND))

    assert addressing.is_addressed(TEXT) is False


def test_the_local_judge_at_exactly_the_threshold_is_not_addressed() -> None:
    from runtime.judge.local import LocalJudge

    addressing = addressing_with(LocalJudge())

    assert addressing.is_addressed(TEXT) is False


def test_a_local_only_judge_leaves_an_unknown_sentence_unrun() -> None:
    from runtime.judge.local import LocalJudge

    lc, session, notes = make_command(BRAIN_TABLE, LocalJudge())

    lc.finish(TEXT, "en")

    assert session.calls == []
    assert any(note.get("reason") == "the local judge answered" for note in notes)


def test_the_threshold_of_the_configured_file_is_read() -> None:
    from runtime.addressing import limits

    assert limits().threshold == 0.5
    assert limits().timeout_in_seconds == 1.5


def test_addressing_uses_the_current_connection_after_invalidation() -> None:
    import threading
    from types import SimpleNamespace

    from runtime.addressing import connected_judge

    first = FakeJudge(0.1)
    second = FakeJudge(0.9)

    class Connection:
        def __init__(self) -> None:
            self.lock = threading.RLock()
            self._generation = 0
            self.selected = first
            self.live = SimpleNamespace(cloud=SimpleNamespace(brain=first))

        def refresh(self) -> None:
            self.live.cloud = SimpleNamespace(brain=self.selected) if self.selected else None

        def invalidate(self) -> None:
            self._generation += 1

    connection = Connection()

    def selection() -> tuple[bool, str]:
        return connection.selected is not None, str(id(connection.selected))

    addressing = addressing_with(connected_judge(connection, lambda planner: planner, selection))
    addressing.mode = "always"

    assert addressing.ignores("first", [], False)
    with connection.lock:
        connection.selected = second
        connection._generation += 1
    assert not addressing.ignores("second", [], False)
    with connection.lock:
        connection.selected = None
        connection._generation += 1
    assert addressing.ignores("third", [], False)
    with connection.lock:
        connection.selected = first
        connection._generation += 1
    assert addressing.ignores("fourth", [], False)
    assert first.asked == 2
    assert second.asked == 1
    assert second.evidence == ["second"]
    assert first.evidence == ["first", "fourth"]


def test_addressing_refreshes_a_connection_that_finished_building_after_consent_changed() -> None:
    import threading
    from types import SimpleNamespace

    from runtime.addressing import connected_judge

    previous = FakeJudge(0.1)
    current = FakeJudge(0.9)

    class Connection:
        def __init__(self) -> None:
            self.lock = threading.RLock()
            self._generation = 0
            self.loaded = True
            self.live = SimpleNamespace(cloud=SimpleNamespace(brain=previous))

        def invalidate(self) -> None:
            self._generation += 1
            self.loaded = False

        def refresh(self) -> None:
            if not self.loaded:
                self.live.cloud = SimpleNamespace(brain=current)
                self.loaded = True

    connection = Connection()
    addressing = addressing_with(connected_judge(connection, lambda planner: planner, lambda: (True, "new")))

    assert addressing.is_addressed("new utterance")
    assert previous.asked == 0
    assert current.asked == 1
