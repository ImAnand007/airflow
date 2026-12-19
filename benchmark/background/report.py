from __future__ import annotations

from benchmark.background.acceptance import stray_focus_changes
from benchmark.background.runner import BackgroundResult

HEADER = ("| task | ok | checks | witness | samples | focus steals | pointer moves | time in front s | "
          "bring-forward | why |")
DIVIDER = "|---|---|---|---|---:|---:|---:|---:|---|---|"


def report(results: list[BackgroundResult]) -> str:
    """One markdown row per background task, then the summary line."""
    rows = [HEADER, DIVIDER]
    rows.extend(_row(each) for each in results)
    rows.append("")
    rows.append(summary(results))
    return "\n".join(rows)


def summary(results: list[BackgroundResult]) -> str:
    """The background tasks in one line: how many passed and how much the user was disturbed."""
    watched = [each for each in results if each.verdict is not None]
    forward = [interval for each in watched if each.needs_front for interval in each.verdict.forward_intervals]
    passed = sum(1 for each in results if each.result.ok)
    clean = sum(1 for each in watched if each.witness_ok)
    steals = sum(_steals(each) for each in watched)
    moves = sum(len(each.verdict.pointer_moves) for each in watched)
    longest = max((each.verdict.longest_away_in_seconds for each in watched), default=0.0)
    back = sum(1 for interval in forward if interval.away.returned)
    typed = sum(each.typed_into_user_app for each in results)
    return (f"background tasks {len(results)} · passed {passed}/{len(results)} · witness accepted "
            f"{clean}/{len(results)} · focus steals {steals} · pointer moves {moves} · longest out of front "
            f"{longest:.2f} s · user's app back after a bring-forward {back}/{len(forward)} · "
            f"characters in the user's window {typed}")


def _row(each: BackgroundResult) -> str:
    why = str(each.result.reason).replace("|", "\\|")
    checks = "ok" if each.checks_ok else "BAD"
    if each.verdict is None:
        return f"| {each.result.id} | {_ok(each)} | {checks} | not watched | 0 | - | - | - | - | {why} |"

    verdict = each.verdict
    return (f"| {each.result.id} | {_ok(each)} | {checks} | {_witness(each)} | {verdict.samples_taken} | "
            f"{_steals(each)} | {len(verdict.pointer_moves)} | {verdict.total_away_in_seconds:.2f} | "
            f"{_bring_forward(each)} | {why} |")


def _ok(each: BackgroundResult) -> str:
    return "ok" if each.result.ok else "BAD"


def _witness(each: BackgroundResult) -> str:
    if not each.witness_ok:
        return "BAD"
    return "one bring-forward" if each.needs_front else "clean"


def _steals(each: BackgroundResult) -> int:
    return len(stray_focus_changes(each.verdict, each.needs_front))


def _bring_forward(each: BackgroundResult) -> str:
    intervals = each.verdict.forward_intervals
    if not intervals:
        return "-"

    described = []
    for interval in intervals:
        back = f"back after {interval.away.seconds:.2f} s" if interval.away.returned else "never back"
        pointer = "" if interval.pointer_back else ", pointer left moved"
        described.append(back + pointer)
    return "; ".join(described)
