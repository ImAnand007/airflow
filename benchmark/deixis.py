from __future__ import annotations

import os
import statistics
import time
from dataclasses import dataclass

import yaml

from runtime.axtree import ACTIONABLE, Element, Snapshot
from runtime.deixis.pointing import Pointing
from runtime.fast import BRAIN, READY, Router
from runtime.pointer import POLL_INTERVAL_IN_SECONDS, PointerRecorder, PointerSample
from transcription.base import Update

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES_PATH = os.path.join(ROOT, "data", "eval", "deixis.yaml")
TRAILING_AUDIO_IN_SECONDS = 0.25
ROLES = {kind: role for role, kind in reversed(list(ACTIONABLE.items()))}
TIMING_REPEATS = 200
CROWDED_SCREEN_ELEMENTS = 400
# The words and the pointer's path of a case are on one clock that starts with the first audio of
# the stream, as the microphone stamps it.
STREAM_CAPTURED_AT_IN_SECONDS = 0.0


@dataclass(frozen=True)
class Case:
    id: str
    lang: str
    words: tuple[tuple[str, float, float], ...]
    is_timed: bool
    audio_in_seconds: float
    pointer: tuple[tuple[float, float, float], ...]
    screen: tuple[tuple, ...]
    expect: tuple[str, ...]
    known_miss: str = ""
    lag_in_seconds: float = 0.0

    @property
    def text(self) -> str:
        return " ".join(word for word, _, _ in self.words)


def load_cases(path: str = CASES_PATH) -> list[Case]:
    """The cases of the replay set, in the file's order."""
    with open(path, encoding="utf-8") as file:
        cases = yaml.safe_load(file)["cases"]
    return [_case(entry) for entry in cases]


def _case(entry: dict) -> Case:
    words = tuple((str(word), float(start), float(end)) for word, start, end in entry["words"])
    audio = float(entry.get("audio") or words[-1][2] + TRAILING_AUDIO_IN_SECONDS)
    pointer = tuple(tuple(float(value) for value in point) for point in entry["pointer"])
    screen = tuple(tuple(row) for row in entry["screen"])
    return Case(entry["id"], entry["lang"], words, bool(entry.get("timed", True)), audio, pointer, screen,
                tuple(entry["expect"]), str(entry.get("known_miss") or ""), float(entry.get("lag") or 0.0))


def snapshot(case: Case, extra_elements: int = 0) -> Snapshot:
    """The case's screen; `extra_elements` adds that many more far from the pointer's path, to
    time the resolution on a screen as full as a real one."""
    elements = [Element(int(row[0]), ROLES[row[1]], row[1], row[2], frame=[float(value) for value in row[3:7]],
                        enabled=len(row) < 8) for row in case.screen]
    elements += [Element(1000 + n, "AXButton", "button", f"b{n}", frame=[2000.0 + n, 2000.0, 10.0, 10.0])
                 for n in range(extra_elements)]
    return Snapshot(app={"name": "Replay", "pid": 1}, elements=elements)


def _position(case: Case, seconds: float) -> tuple[float, float]:
    """Where the pointer is at `seconds`, moving in a straight line between waypoints."""
    path = case.pointer
    if seconds <= path[0][0]:
        return path[0][1], path[0][2]
    for (start, x0, y0), (end, x1, y1) in zip(path, path[1:]):
        if start <= seconds <= end:
            share = (seconds - start) / (end - start) if end > start else 1.0
            return x0 + (x1 - x0) * share, y0 + (y1 - y0) * share
    return path[-1][1], path[-1][2]


class ReplayRecorder(PointerRecorder):
    def __init__(self, case: Case):
        super().__init__(source=None, clock=lambda: case.audio_in_seconds + case.lag_in_seconds)
        self.case = case

    def start(self) -> None:
        self.trail.clear()
        steps = int((self.case.audio_in_seconds + 1.0) / POLL_INTERVAL_IN_SECONDS)
        for step in range(steps + 1):
            seconds = step * POLL_INTERVAL_IN_SECONDS
            self.trail.add(PointerSample(seconds, *_position(self.case, seconds)))

    def stop(self) -> None:
        self.trail.clear()

    def wait_until(self, seconds: float) -> None:
        """The whole path is in the trail from the start: there is nothing to wait for."""


def update(case: Case) -> Update:
    """The final decode of the case, read `lag_in_seconds` after it ends (the decode itself took
    no time)."""
    times = [(start, end) for _, start, end in case.words] if case.is_timed else []
    return Update(case.audio_in_seconds, case.text, [(word, 1.0) for word, _, _ in case.words], [], case.lang,
                  0.0, seq=1, word_times=times, word_times_exact=case.is_timed)


def make_router() -> Router:
    return Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)


def _rule_lines(step) -> list[str]:
    """A step the rules resolved: its line, or the lines of its recipe."""
    return [step.line] if step.line else list(step.recipe)


def before(case: Case, router: Router) -> tuple[str, ...]:
    """The rules alone: a step they resolve is its line, the rest goes to the brain as words."""
    lines: list[str] = []
    for step in router.parse(case.text, case.lang, final=True):
        lines.extend(_rule_lines(step) if step.status == READY else [f"@brain {step.text}"])
    return tuple(lines)


def after(case: Case, router: Router, extra_elements: int = 0) -> tuple[str, ...]:
    """The same, with each step the brain would get resolved by the pointer first."""
    pointing = Pointing(ReplayRecorder(case), router)
    screen = snapshot(case, extra_elements)
    pointing.begin(STREAM_CAPTURED_AT_IN_SECONDS)
    pointing.hear(update(case))
    lines: list[str] = []
    for step in router.parse(case.text, case.lang, final=True):
        if step.status != BRAIN:
            lines.extend(_rule_lines(step))
            continue
        pointed = pointing.resolve(step.text, case.lang, lambda: screen)
        lines.extend(pointed.lines if pointed is not None else [f"@brain {step.text}"])
    pointing.end()
    return tuple(lines)


def is_right(case: Case, router: Router, produced: tuple[str, ...]) -> bool:
    """Right when it produced the expected lines; for a case that expects nothing, when the
    sentence goes exactly where the rules alone send it."""
    return produced == (case.expect or before(case, router))


def resolution_milliseconds(case: Case, router: Router, extra_elements: int) -> float:
    """What hearing the final decode and resolving the sentence's steps cost, per utterance."""
    pointing = Pointing(ReplayRecorder(case), router)
    screen = snapshot(case, extra_elements)
    steps = [step for step in router.parse(case.text, case.lang, final=True) if step.status == BRAIN]
    pointing.begin(STREAM_CAPTURED_AT_IN_SECONDS)
    started = time.perf_counter()
    pointing.hear(update(case))
    for step in steps:
        pointing.resolve(step.text, case.lang, lambda: screen)
    elapsed = (time.perf_counter() - started) * 1000.0
    pointing.end()
    return elapsed


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


def _print_cases(cases: list[Case], router: Router) -> None:
    print(f"{'case':46s} {'expected':30s} {'before (rules alone)':34s} after")
    for case in cases:
        today, now = before(case, router), after(case, router)
        verdict = "ok" if is_right(case, router, now) else f"MISS ({case.known_miss or ' | '.join(now)})"
        expected = " | ".join(case.expect) or "(as today)"
        print(f"{case.id:46s} {expected:30s} {' | '.join(today)[:34]:34s} {verdict}")


def _print_totals(cases: list[Case], router: Router) -> None:
    for code in sorted({case.lang for case in cases}):
        mine = [case for case in cases if case.lang == code]
        was = sum(is_right(case, router, before(case, router)) for case in mine)
        now = sum(is_right(case, router, after(case, router)) for case in mine)
        print(f"{code}: before {was}/{len(mine)}  after {now}/{len(mine)}")


def _print_timings(cases: list[Case], router: Router) -> None:
    for extra in (0, CROWDED_SCREEN_ELEMENTS):
        times = [resolution_milliseconds(case, router, extra) for _ in range(TIMING_REPEATS) for case in cases]
        print(f"hearing the final decode and resolving, per utterance, {extra} more elements on screen: "
              f"median {statistics.median(times):.3f} ms, p95 {_percentile(times, 0.95):.3f} ms, "
              f"max {max(times):.3f} ms")


def main() -> int:
    """`python -m benchmark.deixis`: each case of data/eval/deixis.yaml before (the rules alone)
    and after (with the pointer), the totals per language and what the resolution costs. It
    touches no screen, pointer or microphone."""
    router, cases = make_router(), load_cases()
    _print_cases(cases, router)
    _print_totals(cases, router)
    _print_timings(cases, router)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
