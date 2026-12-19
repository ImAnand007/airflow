from runtime.executor import DONE, REFUSED, STOPPED, Result
from runtime.repetition import (FAILED_RUN, RAN_LONGEST, REFUSED_RUN, TOLD_TO_STOP, Pacing, pacing_from,
                                repeat_until_told, summary_status)


class Clock:
    """Time that only moves when the repetition sleeps."""

    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class Runs:
    """Runs one line and notes when; the statuses come from a script, then `done`."""

    def __init__(self, clock: Clock, statuses=()):
        self.clock, self.statuses, self.at = clock, list(statuses), []

    def __call__(self) -> Result:
        self.at.append(self.clock.now)
        return Result(self.statuses.pop(0) if self.statuses else DONE, "scroll down")


def pacing(clock: Clock, interval: float = 0.5, longest: float = 300.0) -> Pacing:
    return Pacing(interval, longest, clock=clock, sleep=clock.sleep)


def test_a_repetition_runs_until_the_stop_flag_is_set():
    clock = Clock()
    runs = Runs(clock)

    repetition = repeat_until_told(runs, lambda: TOLD_TO_STOP if len(runs.at) == 4 else "", pacing(clock))

    assert repetition.runs == 4 and repetition.ended_by == TOLD_TO_STOP


def test_a_repetition_pauses_between_two_runs():
    clock = Clock()
    runs = Runs(clock)

    repeat_until_told(runs, lambda: TOLD_TO_STOP if len(runs.at) == 3 else "", pacing(clock, interval=0.6))

    assert [round(b - a, 6) for a, b in zip(runs.at, runs.at[1:])] == [0.6, 0.6]


def test_a_stop_during_a_pause_ends_it_before_the_next_run():
    clock = Clock()
    runs = Runs(clock)

    repetition = repeat_until_told(runs, lambda: TOLD_TO_STOP if clock.now >= 0.2 else "", pacing(clock, interval=0.6))

    assert repetition.runs == 1 and repetition.ended_by == TOLD_TO_STOP


def test_a_repetition_ends_once_the_longest_it_may_run_has_passed():
    clock = Clock()
    runs = Runs(clock)

    repetition = repeat_until_told(runs, lambda: "", pacing(clock, interval=1.0, longest=5.0))

    assert repetition.ended_by == RAN_LONGEST and repetition.runs == 5 and summary_status(repetition) == DONE


def test_a_refused_run_ends_the_repetition():
    clock = Clock()

    repetition = repeat_until_told(Runs(clock, [DONE, REFUSED]), lambda: "", pacing(clock))

    assert repetition.runs == 2 and repetition.ended_by == REFUSED_RUN and summary_status(repetition) == REFUSED


def test_a_failed_run_ends_the_repetition():
    clock = Clock()

    repetition = repeat_until_told(Runs(clock, [DONE, DONE, "failed"]), lambda: "", pacing(clock))

    assert repetition.runs == 3 and repetition.ended_by == FAILED_RUN


def test_a_run_the_executor_stopped_ends_it_as_told_to_stop():
    clock = Clock()

    repetition = repeat_until_told(Runs(clock, [DONE, STOPPED]), lambda: "", pacing(clock))

    assert repetition.ended_by == TOLD_TO_STOP and summary_status(repetition) == STOPPED


def test_the_pacing_comes_from_the_repeat_settings():
    assert (pacing_from({"interval_s": 0.25, "longest_s": 12}).interval_in_seconds,
            pacing_from({"interval_s": 0.25, "longest_s": 12}).longest_in_seconds) == (0.25, 12.0)
