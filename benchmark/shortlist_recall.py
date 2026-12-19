from __future__ import annotations

import argparse
import json
import os

import numpy as np

from action import prompt
from action.prefilter import Prefilter
from runtime.actions import parse
from runtime.axtree import ROOT
from training import screens

LANGUAGES = ("es", "en")
PUBLISHED_SHORTLIST_SIZE = 16


def gold_targets(completion: str) -> set[int]:
    return {target for action in parse(completion) for target in (action.target, action.target2) if target is not None}


def measure_language(prefilter: Prefilter, rows: list[dict], screens_folder: str, sizes: list[int]) -> dict:
    """For each shortlist size: how often every element of the expected reply is in it, and its length."""
    snapshots: dict = {}
    found: dict[int, list[bool]] = {size: [] for size in sizes}
    lengths: dict[int, list[int]] = {size: [] for size in sizes}
    for row in rows:
        targets = gold_targets(row["completion"])
        if not targets:
            continue
        if row["screen"] not in snapshots:
            snapshots[row["screen"]] = screens.load(os.path.join(screens_folder, row["screen"] + ".json"))[1]
        for size in sizes:
            shortlist = prefilter.top(snapshots[row["screen"]], row["say"], size)
            found[size].append(targets <= set(shortlist))
            lengths[size].append(len(shortlist))
    return {size: (found[size], lengths[size]) for size in sizes}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.shortlist_recall",
                                     description="How often the prefilter's shortlist holds the expected elements.")
    parser.add_argument("--data", default=os.path.join(ROOT, "data", "train"))
    parser.add_argument("--screens", default=screens.DIR)
    parser.add_argument("--prefilter", default=None)
    arguments = parser.parse_args(argv)
    prefilter = Prefilter(arguments.prefilter)
    sizes = [prompt.K, PUBLISHED_SHORTLIST_SIZE]
    print(f"prefilter {prefilter.model}; commands of the held-out set whose expected reply names an element")
    print("| lang | shortlist size asked | commands | expected elements all in it | length median / p90 / max |")
    print("|---|---:|---:|---:|---|")
    for lang in LANGUAGES:
        with open(os.path.join(arguments.data, f"heldout.{lang}.jsonl"), encoding="utf-8") as file:
            rows = [json.loads(line) for line in file]
        for size, (found, lengths) in measure_language(prefilter, rows, arguments.screens, sizes).items():
            print(f"| {lang} | {size} | {len(found)} | {100 * np.mean(found):.1f}% | "
                  f"{np.median(lengths):.0f} / {np.percentile(lengths, 90):.0f} / {max(lengths)} |", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
