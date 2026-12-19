"""Score a selector on the held-out screens: commands on screens and apps it never trained on.

    python -m training.eval_selector --model mlx-community/Qwen3.5-2B-MLX-4bit [--adapter adapters/selector-2b]

A command counts as right when the reply has exactly the expected action lines, in order
(`done` at the end is expected; `wait` for commands cut short). Reported per language, with
the decision latency (median and p90, prefilter included) and the share of commands whose
right elements made it into the prefilter's shortlist.
"""
from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np

from runtime import lang as L
from runtime.actions import parse
from runtime.axtree import ROOT

from . import gold as G
from . import screens

DATA = os.path.join(ROOT, "data", "train")


def norm(lines) -> list[str]:
    return [a.line() for a in parse("\n".join(lines) if isinstance(lines, list) else lines)]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.eval_selector")
    ap.add_argument("--model", default=None)
    ap.add_argument("--adapter", default=None)
    ap.add_argument("--limit", type=int, default=0, help="per language")
    ap.add_argument("--lang", action="append")
    ap.add_argument("--tag", default="")
    a = ap.parse_args(argv)
    from action.mlx_selector import MLXSelector
    sel = MLXSelector(a.model, a.adapter)
    scr = {m["id"]: s for m, s in screens.all_screens()}
    report = {"model": sel.model, "langs": {}}
    print(f"model: {sel.model}")
    print("| lang | examples | exact match | full commands | cut (wait) | when the shortlist has the answer | shortlist has the answer | decision median | p90 | tokens per decision (without cache) |")
    print("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for code in a.lang or L.available():
        path = os.path.join(DATA, f"heldout.{code}.jsonl")
        if not os.path.exists(path):
            continue
        rows = [json.loads(l) for l in open(path, encoding="utf-8")]
        if a.limit:
            rows = rows[:: max(1, len(rows) // a.limit)][: a.limit]
        ms, ok, by_kind, misses, toks, toks_nc, listed, ok_listed = [], [], {}, [], [], [], [], []
        for r in rows:
            snap = scr[r["screen"]]
            text, call = sel.decide(code, r["say"], snap, [])
            ms.append(call.ms_total)
            toks.append(call.prompt_tokens)
            toks_nc.append(call.tokens_without_cache)
            want, got = norm(r["completion"].split("\n")), norm(text)
            good = got == want or G.same_thing(snap, want, got)       # the same control reached another way is right
            ok.append(good)
            by_kind.setdefault(r["kind"], []).append(good)
            if r["kind"] == "full":
                listed.append(bool(r.get("gold_in_list")))
                if r.get("gold_in_list"):
                    ok_listed.append(good)
            if not good and len(misses) < 12:
                misses.append({"screen": r["screen"], "say": r["say"], "want": want, "got": text[:120], "in_list": r.get("gold_in_list")})
        k = lambda name: f"{100 * np.mean(by_kind[name]):.1f}% ({len(by_kind[name])})" if by_kind.get(name) else "n/a"
        report["langs"][code] = {"n": len(rows), "exact": round(float(np.mean(ok)), 4),
                                 "by_kind": {n: round(float(np.mean(v)), 4) for n, v in by_kind.items()},
                                 "exact_when_listed": round(float(np.mean(ok_listed)), 4) if ok_listed else None,
                                 "shortlist_recall": round(float(np.mean(listed)), 4) if listed else None,
                                 "decision_ms": {"median": round(float(np.median(ms)), 1), "p90": round(float(np.percentile(ms, 90)), 1)},
                                 "tokens_per_decision": {"with_cache": int(np.median(toks)), "without_cache": int(np.median(toks_nc))},
                                 "misses": misses}
        print(f"| {code} | {len(rows)} | {100 * np.mean(ok):.1f}% | {k('full')} | {k('cut')} | {100 * np.mean(ok_listed) if ok_listed else 0:.1f}% "
              f"| {100 * np.mean(listed) if listed else 0:.1f}% | {np.median(ms):.0f} ms | {np.percentile(ms, 90):.0f} ms "
              f"| {int(np.median(toks))} ({int(np.median(toks_nc))}) |", flush=True)
    name = "eval." + (a.tag or ("trained" if sel.adapter or "models/selector" in sel.model else "base")) + "." + os.path.basename(sel.model_id) + ".json"
    with open(os.path.join(DATA, name), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("saved", os.path.join("data/train", name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
