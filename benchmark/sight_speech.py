"""From the end of a spoken instruction to a click on something with no name, with and without
the plan being asked for while the words are still being said (data/fast.yaml: draft).

The instructions are spoken by the Mac's own speech synthesiser, so no person's voice is used,
and played to the pipeline at real-time speed. Drives the browser in front on the drawn icons page:

    python3 -m http.server 4174 --bind 127.0.0.1 --directory benchmark/sight
    FREEFALL_LOOK=1 python -m benchmark.sight_speech
"""
from __future__ import annotations

import argparse
import os
import statistics
import subprocess
import tempfile
import time

import transcription
from action import trigger
from benchmark.sight_click import browser
from benchmark.tasks import _real
from runtime import live as live_module
from runtime.audio import FileSource
from runtime.live import listen

PAGE = "http://127.0.0.1:4174/icons.html?seed={seed}"
VOICE = "Flo (Español (México))"
# Said the way the synthesiser's voice says it clearly; the speech model mishears its "apretá".
SAID = [("aprieta el círculo rojo", "circle"), ("aprieta el triángulo verde", "triangle"), ("aprieta el cuadrado azul", "square"),
        ("aprieta la estrella amarilla", "star"), ("aprieta la cruz negra", "cross")]
ROUNDS = 3


def spoken(folder: str, text: str, index: int) -> str:
    path = os.path.join(folder, f"said-{index}.wav")
    subprocess.run(["say", "-v", VOICE, "-o", path, "--data-format=LEI16@16000", text], check=True)
    return path


def drafting(enabled: bool) -> None:
    """Turn the plan made while speaking on or off for this process only: the file is not touched."""
    shipped = live_module.config.__wrapped__ if hasattr(live_module.config, "__wrapped__") else live_module.config

    def configured() -> dict:
        settings = dict(shipped())
        settings["draft"] = {**(settings.get("draft") or {}), "sight": enabled}
        return settings

    configured.__wrapped__ = shipped
    live_module.config = configured


def main() -> None:
    context = _real(argparse.Namespace(brain=None, verbose=False))
    live, backend = context["live"], transcription.load("auto", None)
    live.trigger = trigger.load()                              # as in the product: a command that sounds whole ends at once
    with tempfile.TemporaryDirectory() as folder:
        sounds = [spoken(folder, text, index) for index, (text, _) in enumerate(SAID)]
        every: dict[bool, list] = {False: [], True: []}
        for enabled in (False, True) * ROUNDS:                  # in turn, so that a slow minute of the provider falls on both
            drafting(enabled)
            for index, (text, name) in enumerate(SAID):
                browser(f'set URL of active tab of front window to "{PAGE.format(seed=index + 3 + 10 * enabled)}"')
                browser("activate")
                time.sleep(1.6)
                context["ex"].stop.clear()
                live.start()
                live.last_site = None
                with FileSource(sounds[index], tail_s=2.0) as source:
                    reports = list(listen(source, backend, live, "es", once=True))
                report = reports[0] if reports else None
                right = browser("return URL of active tab of front window").endswith(f"#clicked={name}")
                every[enabled].append((report.ms_first_action if report else None, right, bool(getattr(live, "draft_used", False))))
                print(f"  draft {'on ' if enabled else 'off'}  {text:30s} heard {getattr(report, 'transcript', '')!r:34s} "
                      f"end of speech to click {every[enabled][-1][0]} ms   right {right}   planned while speaking {every[enabled][-1][2]}")
        for enabled, rows in every.items():
            times = [ms for ms, right, _ in rows if ms is not None and right]
            ahead = [ms for ms, right, drafted in rows if ms is not None and right and drafted]
            print(f"draft {'on ' if enabled else 'off'}: end of speech to click, median {statistics.median(times):.0f} ms "
                  f"(min {min(times):.0f}, max {max(times):.0f}), right {sum(r for _, r, _ in rows)}/{len(rows)}, "
                  f"planned while speaking {len(ahead)}/{len(rows)}"
                  + (f", those: median {statistics.median(ahead):.0f} ms" if ahead else ""))

if __name__ == "__main__":
    main()
