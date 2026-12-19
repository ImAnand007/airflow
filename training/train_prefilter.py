"""Fine-tune the prefilter's embedding model on our own (command -> element) pairs, on this Mac.

    python -m training.train_prefilter --steps 1500

Each step takes one screen, embeds all of its element labels and a batch of commands said on
that screen, and trains the model to rank each command's own element first among the screen's
elements (cross-entropy over the cosine similarities). That is exactly the prefilter's job at
run time. Screens of the held-out split are never used; recall on them is printed before and
after, so the gain is a measured one.

Everything stays on the Mac: it reads the full local screens, and writes models/prefilter/.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import time

import numpy as np

from runtime import lang as L
from runtime.axtree import ROOT

from . import gold as G
from . import screens

DATA = os.path.join(ROOT, "data", "train")
OUT = os.path.join(ROOT, "models", "prefilter")


def load_pairs():
    """{screen id: [(command, [gold element ids])]}, by split."""
    by = {"train": {}, "heldout": {}}
    for code in L.available():
        path = os.path.join(DATA, f"commands.{code}.jsonl")
        if not os.path.exists(path):
            continue
        for line in open(path, encoding="utf-8"):
            c = json.loads(line)
            gold = sorted({int(i) for l in c["do"] for i in re.findall(r"#(\d+)", l)})
            if gold:
                by["heldout" if G.is_held(c["screen"]) else "train"].setdefault(c["screen"], []).append((c["say"], gold, code))
    return by


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.train_prefilter")
    ap.add_argument("--model", default="intfloat/multilingual-e5-small")
    ap.add_argument("--steps", type=int, default=1500)
    ap.add_argument("--public", action="store_true", help="learn only from the screens and commands that pass the publication filter")
    ap.add_argument("--out", default=OUT, help="where the fine-tuned model is written (models/prefilter is the one in use)")
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--temperature", type=float, default=0.05)
    ap.add_argument("--max-labels", type=int, default=260, help="elements of a screen used per step (the gold ones always)")
    a = ap.parse_args(argv)
    import torch
    from transformers import AutoModel, AutoTokenizer
    rng = random.Random(0)
    torch.manual_seed(0)
    dev = "mps" if torch.backends.mps.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(a.model)
    net = AutoModel.from_pretrained(a.model).to(dev)
    scr = {m["id"]: s for m, s in screens.all_screens()}
    if a.public:
        # A model that will be given to someone else learns only from what could be published:
        # the same screens, with the same things removed, as the data sent to a rented GPU.
        from . import public as P
        rx = P.identifiers()
        root = scr.get("settings")
        sidebar = {e.label for e in root.elements if e.kind in ("row", "cell") and not rx.search(L.fold(e.label))} if root else set()
        metas = {m["id"]: m for m, _ in screens.all_screens()}
        scr = {sid: clean for sid, s in scr.items() if (clean := P.sanitize(metas[sid], s, rx, sidebar)) is not None}
    labels = {sid: [(e.id, f"{e.kind} {e.label}") for e in s.elements if e.label or e.kind in ("textfield", "textarea", "searchfield")]
              for sid, s in scr.items()}
    pairs = load_pairs()
    if a.public:
        for split in pairs:
            pairs[split] = {sid: [(say, gold, code) for say, gold, code in items
                                  if not rx.search(L.fold(say)) and all(scr[sid].get(i) is not None for i in gold)]
                            for sid, items in pairs[split].items() if sid in scr}

    def embed(texts, prefix, grad=False):
        out = []
        for i in range(0, len(texts), 128):
            b = tok([prefix + t for t in texts[i:i + 128]], padding=True, truncation=True, max_length=48, return_tensors="pt").to(dev)
            with torch.set_grad_enabled(grad):
                h = net(**b).last_hidden_state
            m = b["attention_mask"][..., None]
            out.append(torch.nn.functional.normalize((h * m).sum(1) / m.sum(1), dim=-1))
        return torch.cat(out)

    def recall(split="heldout", ks=(8, 16, 32), per_screen=120):
        net.eval()
        hits = {code: {k: 0 for k in ks} for code in L.available()}
        n = {code: 0 for code in L.available()}
        r = random.Random(1)
        for sid, items in pairs[split].items():
            ids = [i for i, _ in labels[sid]]
            E = embed([t for _, t in labels[sid]], "passage: ")
            sample = r.sample(items, min(per_screen, len(items)))
            Q = embed([s for s, _, _ in sample], "query: ")
            order = torch.argsort(Q @ E.T, dim=1, descending=True).cpu().numpy()
            for row, (_, gold, code) in zip(order, sample):
                if any(g not in ids for g in gold):
                    continue
                n[code] += 1
                for k in ks:
                    hits[code][k] += all(g in {ids[j] for j in row[:k]} for g in gold)
        return {code: {k: round(100 * hits[code][k] / max(1, n[code]), 1) for k in ks} | {"n": n[code]} for code in hits}

    before = recall()
    print("held-out recall before:", before, flush=True)
    opt = torch.optim.AdamW(net.parameters(), lr=a.lr, weight_decay=0.01)
    sids = [s for s in pairs["train"] if len(pairs["train"][s]) >= 4]
    weights = [len(pairs["train"][s]) for s in sids]
    t0, run = time.time(), []
    for step in range(1, a.steps + 1):
        net.train()
        sid = rng.choices(sids, weights)[0]
        items = rng.sample(pairs["train"][sid], min(a.batch, len(pairs["train"][sid])))
        lab = labels[sid]
        need = {g for _, gold, _ in items for g in gold}
        if len(lab) > a.max_labels:
            rest = [x for x in lab if x[0] not in need]
            lab = [x for x in lab if x[0] in need] + rng.sample(rest, a.max_labels - len(need))
        pos = {eid: j for j, (eid, _) in enumerate(lab)}
        items = [it for it in items if all(g in pos for g in it[1])]
        if not items:
            continue
        E = embed([t for _, t in lab], "passage: ", grad=True)
        Q = embed([s for s, _, _ in items], "query: ", grad=True)
        logp = torch.log_softmax((Q @ E.T) / a.temperature, dim=1)
        loss = -torch.stack([logp[i, [pos[g] for g in gold]].mean() for i, (_, gold, _) in enumerate(items)]).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        run.append(loss.item())
        if step % 100 == 0:
            print(f"step {step:5d}  loss {np.mean(run):.4f}  {time.time() - t0:.0f} s", flush=True)
            run = []
        if step % 500 == 0 or step == a.steps:
            print("   held-out recall:", recall(), flush=True)
    after = recall()
    os.makedirs(a.out, exist_ok=True)
    net.eval()
    net.save_pretrained(a.out)
    tok.save_pretrained(a.out)
    with open(os.path.join(a.out, "report.json"), "w") as f:
        json.dump({"base": a.model, "steps": a.steps, "seconds": round(time.time() - t0), "heldout_recall_before": before,
                   "heldout_recall_after": after}, f, indent=1)
    print(f"done in {time.time() - t0:.0f} s -> models/prefilter | before {before} | after {after}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
