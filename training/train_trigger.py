"""Train the trigger on data/train/trigger.train.jsonl and report on the held-out screens.

    python -m training.train_trigger

Reports, per language: accuracy, and the two errors that matter at run time: "wrong fire"
(says act on a command that is still being spoken) and "late" (says wait on a finished one).
"""
from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np

from runtime.axtree import ROOT
from action.trigger import DIM, PATH, features

DATA = os.path.join(ROOT, "data", "train")


def read(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return [json.loads(l) for l in f]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.train_trigger")
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--lr", type=float, default=0.15)
    ap.add_argument("--l2", type=float, default=1e-6)
    ap.add_argument("--threshold", type=float, default=0.8)
    a = ap.parse_args(argv)
    train, held = read("trigger.train.jsonl"), read("trigger.heldout.jsonl")
    X = [features(r["text"], r["lang"]) for r in train]
    y = np.array([r["label"] == "act" for r in train], dtype=np.float32)
    w, b = np.zeros(DIM, dtype=np.float32), 0.0
    g2, gb2 = np.full(DIM, 1e-8, dtype=np.float32), 1e-8          # Adagrad
    rng = np.random.default_rng(0)
    t0 = time.time()
    for ep in range(a.epochs):
        loss = 0.0
        for i in rng.permutation(len(X)):
            idx = X[i]
            p = 1.0 / (1.0 + np.exp(-(w[idx].sum() + b)))
            g = p - y[i]
            loss += -np.log(max(p if y[i] else 1 - p, 1e-9))
            grad = g + a.l2 * w[idx]
            g2[idx] += grad * grad
            w[idx] -= a.lr * grad / np.sqrt(g2[idx])
            gb2 += g * g
            b -= a.lr * g / np.sqrt(gb2)
        print(f"epoch {ep + 1:2d}  loss {loss / len(X):.4f}", flush=True)
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    np.savez_compressed(PATH, w=w, b=np.float32(b))
    print(f"trained on {len(X)} examples in {time.time() - t0:.0f} s -> {os.path.relpath(PATH, ROOT)} "
          f"({os.path.getsize(PATH) / 1e3:.0f} kB, {int((w != 0).sum())} non-zero weights)")
    print("| lang | held-out examples | accuracy | wrong fires (act on unfinished) | late (wait on finished) |")
    print("|---|---:|---:|---:|---:|")
    out = {}
    for code in sorted({r["lang"] for r in held}):
        rows = [r for r in held if r["lang"] == code]
        pred = [1.0 / (1.0 + np.exp(-(w[features(r["text"], r["lang"])].sum() + b))) >= a.threshold for r in rows]
        gold = [r["label"] == "act" for r in rows]
        acc = np.mean([p == g for p, g in zip(pred, gold)])
        waits = [p for p, g in zip(pred, gold) if not g]
        acts = [p for p, g in zip(pred, gold) if g]
        wf, late = (np.mean(waits) if waits else 0.0), (1 - np.mean(acts) if acts else 0.0)
        out[code] = {"n": len(rows), "accuracy": round(float(acc), 4), "wrong_fire": round(float(wf), 4), "late": round(float(late), 4)}
        print(f"| {code} | {len(rows)} | {100 * acc:.1f}% | {100 * wf:.1f}% | {100 * late:.1f}% |")
    with open(os.path.join(DATA, "trigger.report.json"), "w") as f:
        json.dump({"threshold": a.threshold, "train": len(X), "heldout": out}, f, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
