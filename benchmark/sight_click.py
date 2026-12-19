"""From an instruction to a click on something that has no name, on the real Mac, part by part.

Drives the browser in front: it loads the drawn buttons page (benchmark/sight) with a new layout
for each instruction, asks for one button and times the planner's first line, the picture, the
words read under the point and the click. Needs the pages served and looking on:

    python3 -m http.server 4174 --bind 127.0.0.1 --directory benchmark/sight
    FREEFALL_LOOK=1 python -m benchmark.sight_click
"""
from __future__ import annotations

import argparse
import statistics
import subprocess
import time

from benchmark.tasks import _real
from runtime import axtree, keys, look, pointwords

PAGE = "http://127.0.0.1:4174/buttons.html?seed={seed}"
REQUESTS = ["apretá el botón Pause", "apretá el botón Start", "apretá el botón Reset", "apretá el botón Help", "tocá Start",
            "apretá Help", "dale a Reset", "apretá Pause", "tocá el botón Help", "apretá el botón Reset"]
PARTS = ("click_at", "planner_first_line", "take", "words_at", "capture", "click", "total")


def browser(script: str) -> str:
    return subprocess.run(["osascript", "-e", f'tell application "Google Chrome" to {script}'],
                          capture_output=True, text=True, check=False).stdout.strip()


def timed(spans: dict, module, name: str) -> None:
    original = getattr(module, name)

    def measured(*args, **kwargs):
        started = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            spans.setdefault(name, []).append((time.perf_counter() - started) * 1e3)

    setattr(module, name, measured)


def main() -> None:
    spans: dict = {}
    for module, name in ((look, "take"), (pointwords, "words_at"), (axtree, "capture"), (keys, "click")):
        timed(spans, module, name)
    context = _real(argparse.Namespace(brain=None, verbose=False))
    live, rows = context["live"], []
    for index, said in enumerate(REQUESTS):
        browser(f'set URL of active tab of front window to "{PAGE.format(seed=index + 2)}"')
        browser("activate")
        time.sleep(1.6)
        spans.clear()
        context["ex"].stop.clear()
        live.start()
        live.last_site = None
        live.speech_started()
        began = time.perf_counter()
        report = live.finish(said, "es")
        total = (time.perf_counter() - began) * 1e3
        first = next((action for action in report.actions if action["status"] == "done"), None)
        cloud = [call for call in report.brain_calls if call.get("provider") != "mlx"]
        right = browser("return URL of active tab of front window").endswith(f"seed={index + 2}#clicked={said.split()[-1]}")
        rows.append({"click_at": first["t"] if first else None, "total": total, "right": right,
                     "planner_first_line": cloud[0]["ms_first_line"] if cloud else None,
                     **{name: sum(values) for name, values in spans.items()}})
        print({name: round(value) if isinstance(value, float) else value for name, value in rows[-1].items()})
    for part in PARTS:
        values = [row[part] for row in rows[1:] if row.get(part) is not None]      # the first one opens the connection
        if values:
            print(f"{part:20s} median {statistics.median(values):6.0f} ms   min {min(values):6.0f}   max {max(values):6.0f}")
    print("right:", sum(row["right"] for row in rows), "of", len(rows))


if __name__ == "__main__":
    main()
