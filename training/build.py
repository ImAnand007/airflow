"""Turn validated commands into training and evaluation examples for the selector and the trigger.

    python -m training.build

From data/train/commands.<lang>.jsonl and the saved screens it writes, in data/train/:
  selector.train.jsonl      {"messages": [...], "completion", "gold_in_list", ...}  train-split screens
  selector.valid.jsonl      a small slice of the same, for the loss curve
  heldout.<lang>.jsonl      commands on screens (and apps) never used in training
  trigger.train.jsonl / trigger.heldout.jsonl   {"lang", "text", "label"}: act | wait

Each example carries the prefilter's shortlist for its command. For training, the elements of
the right answer are always put in the shortlist (the model has to learn to choose); for the
held-out sets the shortlist is exactly what the prefilter returns, misses included, so the
reported accuracy is end to end.

Example kinds: `full` (the whole command -> its lines + done), `cut` (the command cut at a word
boundary -> wait), `history` (the lines already executed -> done) and `elsewhere` (a command
that belongs to another app -> open_app).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re

from runtime import lang as L
from runtime.axtree import ROOT
from action import prompt as P
from action.prefilter import Prefilter

from . import gold as G
from . import screens

OUT = os.path.join(ROOT, "data", "train")


def cut(say: str, rng) -> str | None:
    words = say.split()
    if len(words) < 3:
        return None
    return " ".join(words[: rng.randint(1, len(words) - 1)])


def shortlist_recall(golds: list[tuple], hits: list[bool]) -> tuple[int, int]:
    """(hits, targets) over the held-out commands that name a target element.

    A "wait" or "done" example has no element to recall; `all(...)` over an empty target would
    score it as a hit and inflate the share, so those examples are left out of both the numerator
    and the denominator. `golds[i]` is the command's target ids and `hits[i]` whether the
    prefilter's shortlist held all of them.
    """
    asked = [h for g, h in zip(golds, hits) if g]
    return sum(asked), len(asked)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.build")
    ap.add_argument("--p-cut", type=float, default=0.35)
    ap.add_argument("--p-history", type=float, default=0.08)
    ap.add_argument("--p-elsewhere", type=float, default=0.08)
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    rng = random.Random(a.seed)
    pre = Prefilter()
    scr = {m["id"]: (m, s) for m, s in screens.all_screens()}
    native = [m for m, _ in scr.values() if not G.is_held(m["id"]) and m["source"].get("app")]
    stats = {"full": 0}
    held_golds, held_hits = [], []

    def ex(sid, lang, say, history, lines, kind, src, force: tuple = ()):
        meta, snap = scr[sid]
        ids = pre.top(snap, say, P.K, keep=force)
        return {"screen": sid, "lang": lang, "kind": kind, "src": src, "say": say, "candidates": ids,
                "messages": P.messages(snap, ids, lang, say, history), "completion": "\n".join(lines)}

    train, held, trig_train, trig_held = [], {}, [], []
    for code in L.available():
        path = os.path.join(OUT, f"commands.{code}.jsonl")
        if not os.path.exists(path):
            continue
        cmds = [json.loads(l) for l in open(path, encoding="utf-8")]
        held[code] = []
        for c in cmds:
            if c["screen"] not in scr:
                continue
            snap = scr[c["screen"]][1]
            c["do"] = G.fix(snap, c["do"])
            gold = tuple(int(i) for line in c["do"] for i in re.findall(r"#(\d+)", line))
            if any(snap.get(i) is None for i in gold):
                continue
            is_held = G.is_held(c["screen"])
            full = ex(c["screen"], code, c["say"], [], c["do"] + ["done"], "full", c["src"], force=() if is_held else gold)
            full["gold_in_list"] = all(i in full["candidates"] for i in gold)
            if is_held:
                stats["full"] += 1
                held_golds.append(gold)
                held_hits.append(full["gold_in_list"])
            (held[code] if is_held else train).append(full)
            (trig_held if is_held else trig_train).append({"lang": code, "text": c["say"], "label": "act"})
            part = cut(c["say"], rng)
            if part and rng.random() < (0.2 if is_held else a.p_cut):
                (held[code] if is_held else train).append(ex(c["screen"], code, part, [], ["wait"], "cut", c["src"]))
                (trig_held if is_held else trig_train).append({"lang": code, "text": part, "label": "wait"})
            if is_held:
                continue
            if rng.random() < a.p_history:
                train.append(ex(c["screen"], code, c["say"], c["do"], ["done"], "history", c["src"], force=gold))
            app = scr[c["screen"]][0]["source"].get("app")
            if app and c["src"] == "teacher" and rng.random() < a.p_elsewhere:
                others = [m for m in native if m["source"].get("app") != app] + [m for m, _ in scr.values() if not G.is_held(m["id"]) and "url" in m["source"]]
                if others:
                    train.append(ex(rng.choice(others)["id"], code, c["say"], [], [f'open_app "{app}"'], "elsewhere", c["src"]))
    rng.shuffle(train)
    n_valid = min(200, len(train) // 20)
    files = {"selector.valid.jsonl": train[:n_valid], "selector.train.jsonl": train[n_valid:],
             "trigger.train.jsonl": trig_train, "trigger.heldout.jsonl": trig_held}
    files.update({f"heldout.{code}.jsonl": rows for code, rows in held.items()})
    for name, rows in files.items():
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
    kinds: dict = {}
    for r in train:
        kinds[(r["lang"], r["kind"])] = kinds.get((r["lang"], r["kind"]), 0) + 1
    print({k: len(v) for k, v in files.items()})
    print("train examples by (lang, kind):", dict(sorted(kinds.items())))
    hits_n, targets = shortlist_recall(held_golds, held_hits)
    print(f"prefilter on held-out screens: the right elements are in the top {P.K} for "
          f"{100 * hits_n / max(1, targets):.1f}% of the {targets} commands that name a target "
          f"({stats['full']} held-out commands in all)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
