"""d1-2B as the action selector, untrained: the screen as text, the command, and one choice
among the shortlisted elements, "wait" and "other". One forward pass, no token generated."""
import json
import random
import re
import statistics
import sys
import time

from mlx_vlm import load

DATA, COUNT = sys.argv[1], int(sys.argv[2])
model, processor = load("LiquidAI/d1-2B-MLX-4bit")
random.seed(17)
for lang in ("es", "en"):
    lines = open(f"{DATA}/heldout.{lang}.jsonl").read().splitlines()
    random.shuffle(lines)
    right = seen = expressible = 0
    by_kind = {"press": [0, 0], "wait": [0, 0], "other": [0, 0]}
    times, tokens = [], []
    for line in lines[:COUNT]:
        case = json.loads(line)
        user = case["messages"][1]["content"]
        listed = re.findall(r'^#(\d+) (.+)$', user, flags=re.M)
        criteria = {f"#{number}": text for number, text in listed}
        criteria["wait"] = "The command is not finished being spoken yet"
        criteria["other"] = "Something else: text to type, a key, another app, or several steps"
        gold = case["completion"].strip()
        m = re.fullmatch(r"press #(\d+)\ndone", gold)
        want = f"#{m.group(1)}" if m else ("wait" if gold == "wait" else "other")
        kind = "press" if m else want
        state = user.split("Elements:\n", 1)[-1]
        question = {"act": {"type": "choice", "criteria": criteria,
                            "instructions": "Which element does the spoken command ask to press? Choose wait if the sentence is unfinished, other if it is not a single press."}}
        t = time.perf_counter()
        out = model.system_one(state, question)
        times.append((time.perf_counter() - t) * 1e3)
        tokens.append(out["usage"]["input_tokens"])
        got = out["answers"]["act"].get("choice")
        seen += 1
        right += got == want
        by_kind[kind][0] += got == want
        by_kind[kind][1] += 1
    warm = times[3:]
    print(f"{lang}: {right}/{seen} right  " + "  ".join(f"{k} {a}/{b}" for k, (a, b) in by_kind.items())
          + f"  ms median {statistics.median(warm):.0f} p90 {sorted(warm)[int(len(warm) * 0.9)]:.0f}  tokens median {statistics.median(tokens):.0f}", flush=True)
