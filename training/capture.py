"""Walk apps and web pages and save their accessibility trees (data/capture_plan.yaml).

    python -m training.capture                 # everything in the plan
    python -m training.capture --only web-     # ids starting with this

It tidies up like the benchmark does: apps it launched are quit and windows it opened are
closed after each screen; pages open in Safari.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

import yaml

from benchmark.run import SANDBOX, Tidy, app_path
from runtime import axtree
from runtime.actions import parse_line
from runtime.executor import Executor
from runtime.safety import DenyAll, StopFlag

from . import screens


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.capture")
    ap.add_argument("--only", action="append")
    ap.add_argument("--page-wait", type=float, default=5.0)
    a = ap.parse_args(argv)
    os.environ["FREEFALL_BROWSER"] = "Safari"
    with open(os.path.join(axtree.ROOT, "data", "capture_plan.yaml"), encoding="utf-8") as f:
        plan = yaml.safe_load(f)["screens"]
    if a.only:
        plan = [s for s in plan if any(s["id"].startswith(p) for p in a.only)]
    reader = axtree.make_reader()
    if not reader.trusted():
        print("Accessibility permission is missing for this terminal.", file=sys.stderr)
        return 2
    ex = Executor(reader, DenyAll(), StopFlag())
    os.makedirs(SANDBOX, exist_ok=True)
    for name in ("alpha.txt", "beta.txt", "gamma.txt", "informe.pdf", "fotos"):
        p = os.path.join(SANDBOX, name)
        if not os.path.exists(p):
            os.makedirs(p) if "." not in name else open(p, "w").close()
    tidy = Tidy(reader)
    n = 0
    try:
        for spec in plan:
            tidy.mark()
            split = spec.get("split", "train")
            try:
                if "url" in spec:
                    tidy.note(app_path=app_path("Safari"))
                    subprocess.run(["/usr/bin/open", "-a", "Safari", spec["url"]], check=False)
                    reader.pump(a.page_wait)
                else:
                    tidy.note(app_path=app_path(spec["app"]))
                    subprocess.run(["/usr/bin/open", "-a", spec["app"]], check=False)
                    reader.pump(1.8)
                    front = reader.front() or {}
                    if os.path.realpath(front.get("path") or "") != os.path.realpath(app_path(spec["app"]) or "-"):
                        print(f"  skip {spec['id']}: {spec['app']} did not come to the front", flush=True)
                        continue                      # never send keys to whatever else is in front
                    for line in spec.get("do", []):
                        act = parse_line(line.replace("{sandbox}", SANDBOX))
                        if act.verb == "open_path":
                            tidy.note(folder=act.text)
                        ex.run(act, None, "en")
                        reader.pump(0.8)
                snap = axtree.capture(reader, max_nodes=2500, budget_s=3.0)
                want = "com.apple.Safari" if "url" in spec else None
                if want and snap.app.get("bundle_id") != want:
                    print(f"  skip {spec['id']}: front app is {snap.app.get('bundle_id')}", flush=True)
                    continue
                screens.save(snap, spec["id"], split, {k: spec[k] for k in ("app", "url") if k in spec})
                n += 1
                print(f"  {spec['id']:28s} {split:8s} {len(snap.elements):4d} elements  {snap.stats['ms']:.0f} ms", flush=True)
                rows = [e for e in snap.elements if e.kind == "row" and e.label][: spec.get("explore_rows", 0)]
                for i, row in enumerate(rows[1:], 1):          # the first row is the account, not a section
                    reader.ax.set_attr(row.handle, "AXSelected", True)
                    reader.pump(1.4)
                    sub = axtree.capture(reader, max_nodes=2500, budget_s=3.0)
                    sid = f"{spec['id']}-{i:02d}"
                    screens.save(sub, sid, split, {"app": spec["app"], "row": i})
                    n += 1
                    print(f"  {sid:28s} {split:8s} {len(sub.elements):4d} elements", flush=True)
            except Exception as e:  # noqa: BLE001  one screen must not stop the walk
                print(f"  failed {spec['id']}: {type(e).__name__}: {e}", flush=True)
            finally:
                tidy.clean()
    finally:
        tidy.clean()
        tidy.restore()
    print(f"{n} screens in {os.path.relpath(screens.DIR, axtree.ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
