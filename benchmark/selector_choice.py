from __future__ import annotations

import argparse
import os
import time
from dataclasses import dataclass

import numpy as np

from action import prompt
from action.mlx_selector import MLXSelector
from action.prefilter import Prefilter
from benchmark.selector_time import (DEFAULT_CASES, SEED, WARM_UP_RUNS, Case, cache_after_system, load_cases,
                                     milliseconds_since, step_function)
from runtime.actions import parse
from runtime.axtree import ROOT
from training import screens

WAIT = "wait"
END_OF_REPLY = "\ndone"


@dataclass
class Choice:
    greedy_reply: str
    greedy_ms: float
    chosen_reply: str | None
    first_pass_ms: float
    scoring_ms: float
    expected: list[str]


def broadcast_cache(selector: MLXSelector, cache: list, batch: int) -> list:
    """The same cached prompt, once per option."""
    mx = selector.mx
    copies = selector._make_cache(selector.net)
    for copy, layer in zip(copies, cache):
        keys, values = layer.keys[..., :layer.offset, :], layer.values[..., :layer.offset, :]
        copy.state = (mx.repeat(keys, batch, axis=0), mx.repeat(values, batch, axis=0), layer.offset)
    return copies


def score_options(selector: MLXSelector, cache: list, options: list[list[int]]) -> list[float]:
    """Log-probability of each option after its first token, all options in one batched pass."""
    mx = selector.mx
    end = next(iter(selector.eos))
    width = max(len(option) for option in options) - 1
    inputs = mx.array([option[:-1] + [end] * (width - len(option) + 1) for option in options])
    hidden = selector.net.model(inputs, cache=broadcast_cache(selector, cache, len(options)))
    logits = selector.net.model.embed_tokens.as_linear(hidden).astype(mx.float32)
    log_probs = logits - mx.logsumexp(logits, axis=-1, keepdims=True)
    targets = mx.array([option[1:] + [end] * (width - len(option) + 1) for option in options])
    picked = mx.take_along_axis(log_probs, targets[..., None], axis=-1)[..., 0]
    lengths = mx.array([[1.0 if index < len(option) - 1 else 0.0 for index in range(width)] for option in options])
    return (picked * lengths).sum(axis=-1).tolist()


def choose(selector: MLXSelector, case: Case) -> tuple[str | None, float, float]:
    """The verb from the first pass; for a verb that takes an element, that element scored among the shortlist."""
    shortlist = selector.pre.top(case.snapshot, case.said, prompt.K)
    text = prompt.render(selector.tok, case.snapshot, shortlist, case.lang, case.said, [])
    cache = cache_after_system(selector)
    start = time.perf_counter()
    token_ids = selector.mx.array(selector._encode(text[len(selector._static_text):]))[None]
    logits = step_function(selector, cache)(token_ids)
    verb = selector.tok.decode([int(selector.mx.argmax(logits, axis=-1).item())])
    first_pass_ms = milliseconds_since(start)
    if verb == WAIT:
        return WAIT, first_pass_ms, 0.0
    replies = [f"{verb} #{element_id}{END_OF_REPLY}" for element_id in shortlist]
    options = [selector._encode(reply) + [next(iter(selector.eos))] for reply in replies]
    if any(option[0] != options[0][0] for option in options):
        return None, first_pass_ms, 0.0
    start = time.perf_counter()
    scores = score_options(selector, cache, options)
    return replies[int(np.argmax(scores))], first_pass_ms, milliseconds_since(start)


def normalized(reply: str) -> list[str]:
    return [action.line() for action in parse(reply)]


def measure(selector: MLXSelector, case: Case) -> Choice:
    selector.prime(case.snapshot)
    greedy_reply, call = selector.decide(case.lang, case.said, case.snapshot, [])
    chosen_reply, first_pass_ms, scoring_ms = choose(selector, case)
    return Choice(greedy_reply, call.ms_total - call.ms_prefilter, chosen_reply, first_pass_ms, scoring_ms,
                  normalized(case.completion))


def print_report(choices: list[Choice]) -> None:
    covered = [c for c in choices if c.chosen_reply is not None]
    same = [c.chosen_reply == c.greedy_reply for c in covered]
    print("| | value |\n|---|---:|")
    print(f"| cases | {len(choices)} |")
    waits = sum(c.chosen_reply == WAIT for c in choices)
    print(f"| verb from the first pass is `wait` (nothing more to compute) | {waits} |")
    print(f"| chosen reply equals the greedy reply | {sum(same)}/{len(covered)} |")
    greedy_right = sum(normalized(c.greedy_reply) == c.expected for c in choices)
    print(f"| greedy reply right (expected action lines) | {greedy_right} |")
    print(f"| chosen reply right | {sum(normalized(c.chosen_reply or '') == c.expected for c in choices)} |")
    greedy_ms = [c.greedy_ms for c in choices]
    print(f"| greedy model time (first pass and decode), median / p90 ms | "
          f"{np.median(greedy_ms):.1f} / {np.percentile(greedy_ms, 90):.1f} |")
    total = [c.first_pass_ms + c.scoring_ms for c in covered]
    print(f"| first pass and scoring, median / p90 ms | {np.median(total):.1f} / {np.percentile(total, 90):.1f} |")
    print(f"| scoring alone, median / p90 ms | {np.median([c.scoring_ms for c in covered]):.1f} / "
          f"{np.percentile([c.scoring_ms for c in covered], 90):.1f} |")
    for c in choices:
        if c.chosen_reply != c.greedy_reply:
            print(f"  differs: greedy {c.greedy_reply!r} chosen {c.chosen_reply!r} expected {c.expected}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.selector_choice",
                                     description="Choosing the element by scoring the shortlist instead of decoding.")
    parser.add_argument("--cases", type=int, default=DEFAULT_CASES)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--data", default=os.path.join(ROOT, "data", "train"))
    parser.add_argument("--screens", default=screens.DIR)
    parser.add_argument("--model", default=None)
    parser.add_argument("--prefilter", default=None)
    arguments = parser.parse_args(argv)
    cases = load_cases(arguments.data, arguments.screens, arguments.cases, arguments.seed)
    selector = MLXSelector(arguments.model, prefilter=Prefilter(arguments.prefilter))
    for case in cases[:WARM_UP_RUNS]:
        measure(selector, case)
    print(f"model {selector.model}, {len(cases)} cases, seed {arguments.seed}, {WARM_UP_RUNS} warm-up cases")
    print_report([measure(selector, case) for case in cases])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
