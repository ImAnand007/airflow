"""The pointer the product has today (runtime/vision.py: locate) on the same cases."""
import glob
import json
import statistics
import sys
import time

sys.path.insert(0, "<repo>")
from PIL import Image

from runtime import vision

SET, SIDE = sys.argv[1], int(sys.argv[2])
rows, times = [], []
for path in sorted(glob.glob(f"{SET}/*.json")):
    case = json.load(open(path))
    picture = Image.open(path[:-5] + ".png").convert("RGB")
    scale = min(1.0, SIDE / max(picture.size))
    shown = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS) if scale < 1 else picture
    right = 0
    for target in case["targets"]:
        t = time.perf_counter()
        found = vision.locate(shown, target["label"])
        times.append((time.perf_counter() - t) * 1e3)
        x, y, w, h = target["frame"]
        ok = False
        if found:
            (px, py), (gw, gh) = found
            ok = x <= px / gw <= x + w and y <= py / gh <= y + h
        right += ok
        rows.append({"case": path.split("/")[-1][:-5], "label": target["label"], "ok": ok})
    print(f'{path.split("/")[-1][:-5]:22s} {right:2d}/{len(case["targets"]):2d}', flush=True)
warm = times[3:]
print(f"TOTAL {sum(r['ok'] for r in rows)}/{len(rows)}  side<={SIDE}  ms median {statistics.median(warm):.0f}  p90 {sorted(warm)[int(len(warm) * 0.9)]:.0f}  first {times[0]:.0f}")
