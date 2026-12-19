"""How exactly, and how soon, a model that accepts pictures answers "press this" on a drawn surface.

No screen is captured: the surface is drawn here, with five targets at known places and the marks
the product draws on its pictures (runtime/look.py). Each model is asked for each target twice.

    python -m benchmark.eye deepseek/deepseek-v4.1-flash-1214:nitro anthropic/claude-haiku-5.5
"""
from __future__ import annotations

import base64
import io
import math
import re
import statistics
import sys
import time

import httpx
from PIL import Image, ImageDraw, ImageFont

from runtime import look, secrets

WIDTH, HEIGHT = 1512, 784
NEAR_IN_POINTS = 40
INK = (20, 20, 20)
TARGETS = {"the Pause button": (1010, 215), "the green triangle": (420, 560), "the yellow star": (1180, 590),
           "the Save button": (330, 250), "the red circle": (760, 420)}


def surface() -> Image.Image:
    picture = Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255))
    pen = ImageDraw.Draw(picture)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 20)
    except OSError:
        font = ImageFont.load_default()
    for label, (x, y) in (("Pause", (1010, 215)), ("Save", (330, 250)), ("Start", (630, 180))):
        pen.rounded_rectangle((x - 70, y - 30, x + 70, y + 30), 10, outline=INK, width=3)
        pen.text((x, y), label, fill=INK, font=font, anchor="mm")
    pen.polygon([(420, 520), (375, 600), (465, 600)], fill=(40, 170, 80))
    pen.ellipse((720, 380, 800, 460), fill=(220, 50, 50))
    star = [(1180 + (44 if i % 2 == 0 else 18) * math.sin(i * math.pi / 5), 590 - (44 if i % 2 == 0 else 18) * math.cos(i * math.pi / 5))
            for i in range(10)]
    pen.polygon(star, fill=(240, 190, 30))
    pen.rectangle((880, 520, 950, 590), fill=(50, 90, 220))
    return look.marked(picture)


def data_url(picture: Image.Image) -> str:
    encoded = io.BytesIO()
    picture.save(encoded, "JPEG", quality=look.JPEG_QUALITY)
    return "data:image/jpeg;base64," + base64.b64encode(encoded.getvalue()).decode()


def ask(client: httpx.Client, key: str, model: str, picture: str, what: str) -> tuple[float | None, float | None]:
    """(milliseconds for the whole answer, points between the answer and the target)."""
    note = look.Picture(picture, 1, WIDTH, HEIGHT, 0.0).note()
    body = {"model": model, "temperature": 0, "max_tokens": 60,
            "messages": [{"role": "system", "content": look.sight_prompt()},
                         {"role": "user", "content": [
                             {"type": "text", "text": f'Front app elements:\n#1 canvas "drawing surface {WIDTH} wide {HEIGHT} high"\n\n{note}\n\nCommand (en): press {what}'},
                             {"type": "image_url", "image_url": {"url": picture}}]}]}
    started = time.perf_counter()
    try:
        reply = client.post("https://openrouter.ai/api/v1/chat/completions", json=body, headers={"Authorization": f"Bearer {key}"})
        answer = str(((reply.json().get("choices") or [{}])[0].get("message") or {}).get("content") or "") if reply.status_code == 200 else ""
    except (httpx.HTTPError, ValueError):
        return None, None
    took = (time.perf_counter() - started) * 1e3
    found = re.search(r"press #1 (\d+) (\d+)", answer)
    if found is None:
        return took, None
    x, y = TARGETS[what]
    return took, math.hypot(int(found[1]) - x, int(found[2]) - y)


def main() -> None:
    key = secrets.get("OPENROUTER_API_KEY")
    if not key or len(sys.argv) < 2:
        sys.exit("needs OPENROUTER_API_KEY and at least one model id")
    picture = data_url(surface())
    with httpx.Client(timeout=40) as client:
        for model in sys.argv[1:]:
            ask(client, key, model, picture, "the Pause button")          # the first call opens the connection
            rows = [ask(client, key, model, picture, what) for _ in range(2) for what in TARGETS]
            times = [took for took, _ in rows if took is not None]
            misses = [off for _, off in rows]
            near = sum(1 for off in misses if off is not None and off <= NEAR_IN_POINTS)
            print(f"{model:46s} whole answer median {statistics.median(times) if times else 0:5.0f} ms   "
                  f"within {NEAR_IN_POINTS} points {near}/{len(rows)}   off by {[None if off is None else round(off) for off in misses]}")


if __name__ == "__main__":
    main()
