"""The decision model as its card measures it: PyTorch on the Mac's GPU, bf16, compiled."""
import glob
import json
import random
import statistics
import sys
import time

import torch
from PIL import Image
from transformers import AutoModel

SET = sys.argv[1]
random.seed(11)
model = AutoModel.from_pretrained("LiquidAI/d1-2B", trust_remote_code=True, dtype=torch.bfloat16, use_kernels=False).to("mps")


def median_ms(run, times: int = 20) -> float:
    for _ in range(3):
        run()
    took = []
    for _ in range(times):
        start = time.perf_counter()
        run()
        took.append((time.perf_counter() - start) * 1e3)
    return statistics.median(took)


ticket = "I was charged twice this month. Please refund one of the charges."
one = {"refund": {"type": "noul", "instructions": "Is the customer asking for a refund?"}}
print(f"not compiled: one small question {median_ms(lambda: model.system_one(ticket, one)):.0f} ms", flush=True)
compiled = False
try:
    model.compile()
    compiled = True
    start = time.perf_counter()
    model.system_one(ticket, one)
    print(f"compile: first call {time.perf_counter() - start:.0f} s", flush=True)
    print(f"compiled: one small question {median_ms(lambda: model.system_one(ticket, one)):.0f} ms", flush=True)
except Exception as error:  # noqa: BLE001
    print("compile failed:", repr(error)[:300], flush=True)

right = total = 0
took = []
for path in sorted(glob.glob(f"{SET}/*.json")):
    case = json.load(open(path))
    picture = Image.open(path[:-5] + ".png").convert("RGB")
    points = picture.resize((picture.width // 2, picture.height // 2), Image.LANCZOS)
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
        box = out["answers"]["where"].get("box")
        if box:
            cx, cy = (box["left"] + box["right"]) / 2 * crop.width + left, (box["top"] + box["bottom"]) / 2 * crop.height + top
            right += x <= cx <= x + w and y <= cy <= y + h
        total += 1
warm = sorted(took[5:])
print(f"{'compiled' if compiled else 'not compiled'}: box on a 384-point crop {right}/{total} right, {statistics.median(warm):.0f} ms median, fastest {warm[0]:.0f} ms, p90 {warm[int(len(warm) * 0.9)]:.0f} ms", flush=True)
