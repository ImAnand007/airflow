from __future__ import annotations

from collections.abc import Sequence
from statistics import median

from benchmark.instant.schema import Outcome, Verdict
from benchmark.paired import percentile

HEADER = "| part | commands | no model | right | wrong | before the end | false triggers | p50 ms | p90 ms |"
RULE = "|---|---|---|---|---|---|---|---|---|"
NINETIETH = 90.0


def table(parts: dict[str, Sequence[Outcome]]) -> str:
    """One row for each part of the list."""
    return "\n".join([HEADER, RULE, *(_row(name, outcomes) for name, outcomes in parts.items() if outcomes)])


def failures(outcomes: Sequence[Outcome]) -> str:
    """What a model still had to be asked, and what went wrong, one per line."""
    lines = []
    for outcome in outcomes:
        if outcome.is_early or outcome.verdict is not Verdict.RIGHT:
            verdict = "early" if outcome.is_early else outcome.verdict.value
            ran = "; ".join(f"{heard.line} @{heard.moment}" for heard in outcome.lines) or "-"
            case = outcome.case
            lines.append(f"{verdict:5s} {case.language} {case.scene}/{case.group}: {case.said} -> {ran}")

    return "\n".join(lines)


def _row(name: str, outcomes: Sequence[Outcome]) -> str:
    commands = [outcome for outcome in outcomes if outcome.case.is_command]
    others = [outcome for outcome in outcomes if not outcome.case.is_command]
    without_model = [outcome for outcome in commands if outcome.lines and not outcome.asked]
    right = [outcome for outcome in commands if outcome.is_instant]
    wrong = [outcome for outcome in commands if outcome.verdict is Verdict.WRONG or outcome.is_early]
    ahead = [outcome for outcome in right if outcome.lines[0].moment != "end"]
    false_triggers = sum(outcome.verdict is Verdict.WRONG for outcome in others)
    times = [outcome.decision_ms for outcome in outcomes]

    return (f"| {name} | {len(commands)} | {_share(without_model, commands)} | {_share(right, commands)} | "
            f"{len(wrong)} | {_share(ahead, commands)} | {false_triggers} of {len(others)} | "
            f"{median(times):.2f} | {percentile(times, NINETIETH):.2f} |")


def _share(some: Sequence[Outcome], every: Sequence[Outcome]) -> str:
    return f"{100 * len(some) / len(every):.0f}% ({len(some)})" if every else "-"
