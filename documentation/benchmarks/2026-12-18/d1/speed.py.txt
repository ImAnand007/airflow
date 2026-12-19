"""How fast a decision model answers on this Mac, by variant: one small question, choosing among 8
and among 20 listed controls, and a box on a 384-point crop that holds the control at a random place."""
import glob
import json
import random
import re
import statistics
import sys
import time

from mlx_vlm import load
from PIL import Image

NAME, SET, DATA = sys.argv[1], sys.argv[2], sys.argv[3]
model, processor = load(NAME)
random.seed(11)


def median_ms(run, times: int = 20) -> float:
    run()
    run()
    took = []
    for _ in range(times):
        start = time.perf_counter()
        run()
        took.append((time.perf_counter() - start) * 1e3)
    return statistics.median(took)


ticket = "I was charged twice this month. Please refund one of the charges."
one = {"refund": {"type": "noul", "instructions": "Is the customer asking for a refund?"}}
print(f"{NAME}", flush=True)
print(f"  one small question: {median_ms(lambda: model.system_one(ticket, one)):.0f} ms", flush=True)

for size in (8, 20):
    lines = open(f"{DATA}/heldout.es.jsonl").read().splitlines() + open(f"{DATA}/heldout.en.jsonl").read().splitlines()
    random.shuffle(lines)
    right = total = 0
    took, tokens = [], []
    for line in lines[:80]:
        case = json.loads(line)
        user = case["messages"][1]["content"]
        listed = re.findall(r'^#(\d+) (.+)$', user, flags=re.M)
        gold = re.fullmatch(r"press #(\d+)\ndone", case["completion"].strip())
        want = f"#{gold.group(1)}" if gold else ("wait" if case["completion"].strip() == "wait" else "other")
        if size < len(listed):
            keep = [pair for pair in listed if f"#{pair[0]}" == want]
            rest = [pair for pair in listed if f"#{pair[0]}" != want]
            random.shuffle(rest)
            chosen = {pair[0] for pair in keep + rest[:size - len(keep)]}
            listed = [pair for pair in listed if pair[0] in chosen]
        criteria = {f"#{number}": text for number, text in listed}
        criteria["wait"] = "The command is not finished being spoken yet"
        criteria["other"] = "Something else: text to type, a key, another app, or several steps"
        head, tail = user.split("Elements:\n", 1)[-1].split("\n\nDone:", 1) if "\n\nDone:" in user else (user, "")
        state = "\n".join(f"#{number} {text}" for number, text in listed) + "\n\nDone:" + tail
        question = {"act": {"type": "choice", "criteria": criteria,
                            "instructions": "Which element does the spoken command ask to press? Choose wait if the sentence is unfinished, other if it is not a single press."}}
        start = time.perf_counter()
        out = model.system_one(state, question)
        took.append((time.perf_counter() - start) * 1e3)
        tokens.append(out["usage"]["input_tokens"])
        right += out["answers"]["act"].get("choice") == want
        total += 1
    print(f"  choosing among {size}: {right}/{total} right, {statistics.median(took[3:]):.0f} ms median, {statistics.median(tokens):.0f} tokens", flush=True)

right = total = 0
took, tokens = [], []
for path in sorted(glob.glob(f"{SET}/*.json")):
    case = json.load(open(path))
    picture = Image.open(path[:-5] + ".png").convert("RGB")
    points = picture.resize((picture.width // 2, picture.height // 2), Image.LANCZOS)      # a retina picture, in points
    for target in case["targets"][::2]:
        x, y, w, h = (target["frame"][0] * points.width, target["frame"][1] * points.height, target["frame"][2] * points.width, target["frame"][3] * points.height)
        side = 384
        if w > side - 20 or h > side - 20:
            continue
        left = min(max(0, int(x - random.uniform(10, side - w - 10))), max(0, points.width - side))
        top = min(max(0, int(y - random.uniform(10, side - h - 10))), max(0, points.height - side))
        crop = points.crop((left, top, min(points.width, left + side), min(points.height, top + side)))
        question = {"where": {"type": "box", "instructions": f'Where is the control named "{target["label"]}"?'}}
        start = time.perf_counter()
        out = model.system_one(None, question, media=[crop])
        took.append((time.perf_counter() - start) * 1e3)
        tokens.append(out["usage"]["input_tokens"])
        box = out["answers"]["where"].get("box")
        if box:
            cx, cy = (box["left"] + box["right"]) / 2 * crop.width + left, (box["top"] + box["bottom"]) / 2 * crop.height + top
            right += x <= cx <= x + w and y <= cy <= y + h
        total += 1
print(f"  box on a 384-point crop: {right}/{total} right, {statistics.median(took[3:]):.0f} ms median, {statistics.median(tokens):.0f} tokens", flush=True)
