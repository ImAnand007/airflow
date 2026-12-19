"""d1-2B on pointing cases from real windows: where is the control named X? One forward pass each."""
import glob
import json
import statistics
import sys
import time

from mlx_vlm import load
from PIL import Image

SET, SIDE = sys.argv[1], int(sys.argv[2])
model, processor = load(sys.argv[3] if len(sys.argv) > 3 else "LiquidAI/d1-2B-MLX-4bit")
rows, times, tokens = [], [], []
for path in sorted(glob.glob(f"{SET}/*.json")):
    case = json.load(open(path))
    picture = Image.open(path[:-5] + ".png").convert("RGB")
    scale = min(1.0, SIDE / max(picture.size))
    shown = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS) if scale < 1 else picture
    right = 0
    for target in case["targets"]:
        question = {"where": {"type": "box", "instructions": f'Where is the control named "{target["label"]}"?'}}
        t = time.perf_counter()
        out = model.system_one(None, question, media=[shown])
        times.append((time.perf_counter() - t) * 1e3)
        tokens.append(out["usage"]["input_tokens"])
        box = out["answers"]["where"].get("box")
        x, y, w, h = target["frame"]
        ok = False
        if box:
            cx, cy = (box["left"] + box["right"]) / 2, (box["top"] + box["bottom"]) / 2
            ok = x <= cx <= x + w and y <= cy <= y + h
        right += ok
        rows.append({"case": path.split("/")[-1][:-5], "label": target["label"], "kind": target["kind"], "ok": ok,
                     "found": out["answers"]["where"].get("found"), "box": box})
    print(f'{path.split("/")[-1][:-5]:22s} {right:2d}/{len(case["targets"]):2d}  shown {shown.size}')
warm = times[3:]
print(f"TOTAL {sum(r['ok'] for r in rows)}/{len(rows)}  side<={SIDE}  ms median {statistics.median(warm):.0f}  p90 {sorted(warm)[int(len(warm) * 0.9)]:.0f}  first {times[0]:.0f}  tokens median {statistics.median(tokens):.0f}")
json.dump(rows, open(f"{SET}/../d1-side{SIDE}.json", "w"), ensure_ascii=False, indent=1)
