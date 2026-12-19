"""A vision model that answers with coordinates as text, on the pointing cases from real windows.
Two ways of asking and two ways of reading its numbers are tried on a sample; the best runs on all."""
import glob
import json
import re
import statistics
import sys
import time

from mlx_vlm import generate, load
from mlx_vlm.prompt_utils import apply_chat_template
from PIL import Image

SET, SIDE, NAME = sys.argv[1], int(sys.argv[2]), sys.argv[3]
ASKS = {
    "point": ('Localize an element on the GUI image according to the provided target and output a click position. '
              'You must output a valid JSON following the format: {{"x": int, "y": int}}. Your target is: {label}'),
    "box": 'Outline the position corresponding to the instruction: click on "{label}". The output should be only [x1,y1,x2,y2].',
}
model, processor = load(NAME)
cases = []
for path in sorted(glob.glob(f"{SET}/*.json")):
    case = json.load(open(path))
    picture = Image.open(path[:-5] + ".png").convert("RGB")
    scale = min(1.0, SIDE / max(picture.size))
    shown = picture.resize((round(picture.width * scale), round(picture.height * scale)), Image.LANCZOS) if scale < 1 else picture
    cases += [(path.split("/")[-1][:-5], shown, target) for target in case["targets"]]


def answer(shown, label: str, ask: str):
    prompt = apply_chat_template(processor, model.config, ASKS[ask].format(label=label), num_images=1)
    start = time.perf_counter()
    out = generate(model, processor, prompt, image=[shown], max_tokens=32, verbose=False)
    took = (time.perf_counter() - start) * 1e3
    text = getattr(out, "text", out if isinstance(out, str) else str(out))
    numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text.split("</think>")[-1])][:4]
    if len(numbers) >= 4 and ask == "box":
        point = ((numbers[0] + numbers[2]) / 2, (numbers[1] + numbers[3]) / 2)
    elif len(numbers) >= 2:
        point = (numbers[0], numbers[1])
    else:
        point = None
    return point, took, text


def hits(point, shown, frame) -> dict:
    x, y, w, h = frame
    if point is None:
        return {"grid": False, "pixels": False}
    inside = lambda fx, fy: x <= fx <= x + w and y <= fy <= y + h
    return {"grid": inside(point[0] / 1000, point[1] / 1000), "pixels": inside(point[0] / shown.width, point[1] / shown.height)}


sample = cases[::4]
best, first_text = (None, -1), {}
for ask in ASKS:
    score = {"grid": 0, "pixels": 0}
    for name, shown, target in sample:
        point, _, text = answer(shown, target["label"], ask)
        first_text.setdefault(ask, text[:80].replace("\n", " "))
        for reading, ok in hits(point, shown, target["frame"]).items():
            score[reading] += ok
    for reading, n in score.items():
        print(f"  sample {ask:5s} read as {reading:6s}: {n}/{len(sample)}   e.g. {first_text[ask]!r}", flush=True)
        if n > best[1]:
            best = ((ask, reading), n)
(ask, reading), _ = best
right, times, per_window = 0, [], {}
for name, shown, target in cases:
    point, took, _ = answer(shown, target["label"], ask)
    ok = hits(point, shown, target["frame"])[reading]
    right += ok
    times.append(took)
    won, total = per_window.get(name, (0, 0))
    per_window[name] = (won + ok, total + 1)
print("  " + "  ".join(f"{name} {a}/{b}" for name, (a, b) in per_window.items()))
print(f"TOTAL {NAME}: {right}/{len(cases)} ({100 * right / len(cases):.0f}%)  asked as {ask}, read as {reading}  side<={SIDE}  ms median {statistics.median(times):.0f}  p90 {sorted(times)[int(len(times) * 0.9)]:.0f}", flush=True)
