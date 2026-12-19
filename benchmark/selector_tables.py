from __future__ import annotations

import re
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from benchmark.selector_time import Timing

ONE_ELEMENT_REPLY = re.compile(r"[a-z_]+ #\d+\ndone")


def median_and_p90(values: list[float]) -> str:
    if not values:
        return "n/a"
    return f"{np.median(values):.1f} / {np.percentile(values, 90):.1f}"


def share(flags: list[bool]) -> str:
    return f"{100 * np.mean(flags):.1f}% ({sum(flags)}/{len(flags)})" if flags else "n/a"


def print_stages(timings: list[Timing]) -> None:
    decode = [sum(t.step_ms) for t in timings]
    print("| stage | median / p90 ms | count, median / p90 |\n|---|---:|---:|")
    print(f"| shortlist | {median_and_p90([t.shortlist_ms for t in timings])} | |")
    print(f"| prompt | {median_and_p90([t.prompt_ms for t in timings])} | |")
    print(f"| tokenize | {median_and_p90([t.tokenize_ms for t in timings])} | |")
    print(f"| first pass (prompt after the cached instructions) | {median_and_p90([t.first_pass_ms for t in timings])} "
          f"| {median_and_p90([t.first_pass_tokens for t in timings])} tokens |")
    print(f"| each further token | {median_and_p90([ms for t in timings for ms in t.step_ms])} "
          f"| {median_and_p90([len(t.step_ms) for t in timings])} steps |")
    print(f"| all further tokens | {median_and_p90(decode)} | |")
    print(f"| whole decision (decide) | {median_and_p90([t.decision_ms for t in timings])} | |")
    first_pass_share = [100 * t.first_pass_ms / t.decision_ms for t in timings]
    decode_share = [100 * ms / t.decision_ms for ms, t in zip(decode, timings)]
    print(f"| first-pass share of the decision | {median_and_p90(first_pass_share)} % | |")
    print(f"| decode share of the decision | {median_and_p90(decode_share)} % | |")


def print_per_position(timings: list[Timing]) -> None:
    longest = max(len(t.step_ms) for t in timings)
    print("\n| step after the first pass | cases | median ms |\n|---:|---:|---:|")
    for position in range(longest):
        values = [t.step_ms[position] for t in timings if len(t.step_ms) > position]
        print(f"| {position + 1} | {len(values)} | {np.median(values):.2f} |")


def print_parts(timings: list[Timing]) -> None:
    print("\n| prompt part | tokens median / p90 |\n|---|---:|")
    for part in timings[0].tokens_by_part:
        print(f"| {part} | {median_and_p90([t.tokens_by_part[part] for t in timings])} |")


def print_repeated_work(timings: list[Timing]) -> None:
    repeated = [100 * (1 - t.words_part_ms / t.first_pass_ms) for t in timings]
    cuts = [flag for t in timings for flag in t.cuts_equal_to_previous]
    shared = [100 * value for t in timings for value in t.cuts_shared_share]
    print("\n| same screen, growing words | value |\n|---|---:|")
    print(f"| first pass after the instructions, ms | {median_and_p90([t.first_pass_ms for t in timings])} |")
    print(f"| first pass of the part before the words, ms | {median_and_p90([t.screen_part_ms for t in timings])} |")
    print(f"| first pass of the words on that cached part, ms | {median_and_p90([t.words_part_ms for t in timings])} |")
    print(f"| repeated share of the first pass, % | {median_and_p90(repeated)} |")
    print(f"| tokenization unchanged by the split | {share([t.is_split_stable for t in timings])} |")
    print(f"| part before the words unchanged from the previous cut of the words | {share(cuts)} |")
    print(f"| tokens of that part shared with the previous cut, % median / p90 (mean) | "
          f"{median_and_p90(shared)} ({np.mean(shared):.1f}) |")
    print(f"| right element in the shortlist (cases with a target) | "
          f"{share([t.has_gold_in_shortlist for t in timings if t.has_gold_in_shortlist is not None])} |")
    print(f"| staged replay gives the same reply as decide | {share([t.same_as_decide for t in timings])} |")


def reply_shape(reply: str) -> str:
    if reply == "wait":
        return "wait"
    if ONE_ELEMENT_REPLY.fullmatch(reply):
        return "verb #N, then done"
    return "other"


def print_replies(timings: list[Timing]) -> None:
    shapes = [reply_shape(t.reply) for t in timings]
    print("\n| reply | value |\n|---|---:|")
    for shape in sorted(set(shapes)):
        print(f"| shape: {shape} | {shapes.count(shape)} |")
    ended = [t for t in timings if t.reply.endswith("done") and t.step_ms]
    print(f"| last step after `done` (it gives the end), ms | {median_and_p90([t.step_ms[-1] for t in ended])} |")
    print(f"| same, % of the decision | {median_and_p90([100 * t.step_ms[-1] / t.decision_ms for t in ended])} |")
    fixed = [100 * t.reply.count(" #") * np.median(t.step_ms) / t.decision_ms for t in timings if t.step_ms]
    print(f"| steps whose token the grammar fixes (` #` after a verb), % of the decision | {median_and_p90(fixed)} |")
