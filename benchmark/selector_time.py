from __future__ import annotations

import argparse
import json
import os
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from action import prompt
from action.mlx_selector import MLXSelector
from action.prefilter import Prefilter
from benchmark.selector_tables import print_parts, print_per_position, print_repeated_work, print_replies, print_stages
from benchmark.shortlist_recall import gold_targets
from runtime.axtree import ROOT, Snapshot
from training import screens

DEFAULT_CASES = 60
SEED = 17
WARM_UP_RUNS = 5
LANGUAGES = ("es", "en")
CONTEXT_MARK = "\n\nDone:"
WORDS_MARK = "Command:"
END_MARK = "<|im_end|>"


@dataclass
class Case:
    lang: str
    said: str
    completion: str
    snapshot: Snapshot


@dataclass
class Timing:
    shortlist_ms: float
    prompt_ms: float
    tokenize_ms: float
    first_pass_ms: float
    first_pass_tokens: int
    step_ms: list[float]
    decision_ms: float
    reply: str
    same_as_decide: bool
    tokens_by_part: dict[str, int]
    screen_part_ms: float = 0.0
    words_part_ms: float = 0.0
    is_split_stable: bool = True
    cuts_equal_to_previous: list[bool] = field(default_factory=list)
    cuts_shared_share: list[float] = field(default_factory=list)
    has_gold_in_shortlist: bool | None = None


def load_cases(data_folder: str, screens_folder: str, count: int, seed: int) -> list[Case]:
    """`count` held-out commands, half per language, drawn with a fixed seed."""
    generator = random.Random(seed)
    cases = []
    for lang in LANGUAGES:
        with open(os.path.join(data_folder, f"heldout.{lang}.jsonl"), encoding="utf-8") as file:
            rows = [json.loads(line) for line in file]
        for row in generator.sample(rows, count // len(LANGUAGES)):
            _, snapshot = screens.load(os.path.join(screens_folder, row["screen"] + ".json"))
            cases.append(Case(lang, row["say"], row["completion"], snapshot))
    return cases


def milliseconds_since(start: float) -> float:
    return (time.perf_counter() - start) * 1e3


def cache_after_system(selector: MLXSelector) -> list:
    """A fresh model cache holding the system prompt, as `MLXSelector._decide` builds it."""
    cache = selector._make_cache(selector.net)
    for layer_cache, state in zip(cache, selector._static_state):
        layer_cache.state = state
    return cache


def step_function(selector: MLXSelector, cache: list) -> Callable[[object], object]:
    """The same next-logits step `MLXSelector._decide` uses."""
    mx = selector.mx

    def next_logits(token_ids: object) -> object:
        hidden = selector.net.model(token_ids, cache=cache)[:, -1, :]
        if selector.net.args.tie_word_embeddings:
            return selector.net.model.embed_tokens.as_linear(hidden).astype(mx.float32)
        return selector.net.lm_head(hidden).astype(mx.float32)

    return next_logits


def run_first_pass(selector: MLXSelector, cache: list, token_ids: list[int]) -> float:
    logits = step_function(selector, cache)(selector.mx.array(token_ids)[None])
    start = time.perf_counter()
    selector.mx.eval(logits)
    return milliseconds_since(start)


def timed_decode(selector: MLXSelector, token_ids: list[int]) -> tuple[list[int], float, list[float]]:
    """The real decode loop, stamped at each token: the first pass, then one step per token."""
    cache = cache_after_system(selector)
    stamps, tokens = [], []
    start = time.perf_counter()
    for token, _ in selector._decode_tokens(step_function(selector, cache), selector.mx.array(token_ids)[None]):
        stamps.append(time.perf_counter())
        tokens.append(token)
    end = time.perf_counter()
    if not stamps:
        return tokens, (end - start) * 1e3, []
    edges = stamps + [end]
    return tokens, (stamps[0] - start) * 1e3, [(b - a) * 1e3 for a, b in zip(edges, edges[1:])]


def count_tokens_by_part(selector: MLXSelector, suffix: str) -> dict[str, int]:
    context_at = suffix.index(CONTEXT_MARK)
    words_at = suffix.index(WORDS_MARK)
    end_at = suffix.index(END_MARK, words_at)
    counts = [len(selector._encode(suffix[:index])) for index in (context_at, words_at, end_at, len(suffix))]
    return {"instructions": len(selector._static_ids), "screen list": counts[0],
            "done and language": counts[1] - counts[0], "words": counts[2] - counts[1],
            "chat template end": counts[3] - counts[2]}


def time_split_first_pass(selector: MLXSelector, suffix: str, timing: Timing) -> None:
    """The first pass in two parts: up to the words, then the words on top of that cache."""
    split_at = suffix.index(WORDS_MARK) + len(WORDS_MARK)
    screen_ids, words_ids = selector._encode(suffix[:split_at]), selector._encode(suffix[split_at:])
    timing.is_split_stable = screen_ids + words_ids == selector._encode(suffix)
    cache = cache_after_system(selector)
    timing.screen_part_ms = run_first_pass(selector, cache, screen_ids)
    timing.words_part_ms = run_first_pass(selector, cache, words_ids)


def tokens_before_words(selector: MLXSelector, case: Case, words: str) -> list[int]:
    """The prompt's tokens after the instructions and up to the words, for these words' shortlist."""
    shortlist = selector.pre.top(case.snapshot, words, prompt.K)
    text = prompt.render(selector.tok, case.snapshot, shortlist, case.lang, words, [])
    suffix = text[len(selector._static_text):]
    return selector._encode(suffix[:suffix.index(WORDS_MARK) + len(WORDS_MARK)])


def shared_share(previous: list[int], current: list[int]) -> float:
    shared = next((index for index, (a, b) in enumerate(zip(previous, current)) if a != b),
                  min(len(previous), len(current)))
    return shared / len(current)


def compare_word_cuts(selector: MLXSelector, case: Case, timing: Timing) -> None:
    """For each growing cut of the words: is the part before them the previous cut's, and how much is shared."""
    words = case.said.split()
    parts = [tokens_before_words(selector, case, " ".join(words[:end])) for end in range(1, len(words) + 1)]
    timing.cuts_equal_to_previous = [current == previous for previous, current in zip(parts, parts[1:])]
    timing.cuts_shared_share = [shared_share(previous, current) for previous, current in zip(parts, parts[1:])]


def gold_in_shortlist(case: Case, shortlist: list[int]) -> bool | None:
    targets = gold_targets(case.completion)
    return targets <= set(shortlist) if targets else None


def measure(selector: MLXSelector, case: Case) -> Timing:
    selector.prime(case.snapshot)
    start = time.perf_counter()
    shortlist = selector.pre.top(case.snapshot, case.said, prompt.K)
    shortlist_ms = milliseconds_since(start)
    start = time.perf_counter()
    text = prompt.render(selector.tok, case.snapshot, shortlist, case.lang, case.said, [])
    prompt_ms = milliseconds_since(start)
    suffix = text[len(selector._static_text):]
    start = time.perf_counter()
    token_ids = selector._encode(suffix)
    tokenize_ms = milliseconds_since(start)
    tokens, first_pass_ms, step_ms = timed_decode(selector, token_ids)
    reply, call = selector.decide(case.lang, case.said, case.snapshot, [])
    timing = Timing(shortlist_ms, prompt_ms, tokenize_ms, first_pass_ms, len(token_ids), step_ms, call.ms_total,
                    reply, selector.tok.decode(tokens).strip() == reply, count_tokens_by_part(selector, suffix))
    time_split_first_pass(selector, suffix, timing)
    compare_word_cuts(selector, case, timing)
    timing.has_gold_in_shortlist = gold_in_shortlist(case, shortlist)
    return timing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.selector_time",
                                     description="Where the time of one local selector decision goes.")
    parser.add_argument("--cases", type=int, default=DEFAULT_CASES)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--warm-up", type=int, default=WARM_UP_RUNS)
    parser.add_argument("--data", default=os.path.join(ROOT, "data", "train"))
    parser.add_argument("--screens", default=screens.DIR)
    parser.add_argument("--model", default=None)
    parser.add_argument("--prefilter", default=None)
    arguments = parser.parse_args(argv)
    cases = load_cases(arguments.data, arguments.screens, arguments.cases, arguments.seed)
    start = time.perf_counter()
    selector = MLXSelector(arguments.model, prefilter=Prefilter(arguments.prefilter))
    load_ms = milliseconds_since(start)
    selector.prime(cases[0].snapshot)
    _, first = selector.decide(cases[0].lang, cases[0].said, cases[0].snapshot, [])
    for case in cases[1:1 + arguments.warm_up]:
        selector.decide(case.lang, case.said, case.snapshot, [])
    print(f"model {selector.model}, {len(cases)} cases ({', '.join(LANGUAGES)}), seed {arguments.seed}, "
          f"{arguments.warm_up} warm-up decisions after the first; load {load_ms:.0f} ms, "
          f"first decision after load {first.ms_total:.0f} ms (screen embedded ahead, as at the start of speech)")
    timings = [measure(selector, case) for case in cases]
    print_stages(timings)
    print_per_position(timings)
    print_parts(timings)
    print_repeated_work(timings)
    print_replies(timings)
    print(f"\nthe first case again, warm: {timings[0].decision_ms:.0f} ms (first after load: {first.ms_total:.0f} ms)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
