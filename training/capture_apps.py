"""Save one screen (and its settings window) for every app installed on this Mac.

    python -m training.capture_apps [--only NAME ...] [--web N]

The plan in data/capture_plan.yaml covers a handful of apps by hand. A model that has to drive
any program needs to have seen many: this walks /Applications, /System/Applications and
Utilities, opens each app, saves what its window offers, and quits it again (only apps that
were not running before are opened or quit).

Three lists decide what happens to an app (data/capture_apps.yaml):
- skip: never opened (they use the camera, change the system, hold secrets, or are the
  user's own running tools).
- menus_only: apps whose window is the user's own content (mail, chats, code). Only their menu
  commands that have a shortcut are saved: those are the app's, not the user's. Nothing else
  of those windows is ever written to disk.
- everything else: saved whole, like the screens of the hand-written plan.

With --web N it then opens up to N catalogue sites in Safari (not the private ones) and saves
the page as the accessibility tree gives it.
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import time

import yaml

from runtime import axtree, keys, ready
from runtime.axtree import ROOT, Snapshot

from . import screens

FOLDERS = ("/Applications", "/System/Applications", "/System/Applications/Utilities")


def plan() -> dict:
    with open(os.path.join(ROOT, "data", "capture_apps.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def installed() -> list[tuple[str, str]]:
    out = []
    for folder in FOLDERS:
        for entry in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            if entry.endswith(".app"):
                out.append((entry[:-4], os.path.join(folder, entry)))
    return out


def running() -> set[str]:
    from AppKit import NSWorkspace
    return {str(a.bundleURL().path()) for a in NSWorkspace.sharedWorkspace().runningApplications() if a.bundleURL() is not None}


def quit_app(path: str) -> None:
    from AppKit import NSWorkspace
    for a in NSWorkspace.sharedWorkspace().runningApplications():
        if a.bundleURL() is not None and str(a.bundleURL().path()) == path:
            a.terminate()


def menus_only(snap: Snapshot) -> Snapshot:
    """What an app whose window is the user's own content contributes: its menu commands."""
    keep = [e for e in snap.elements if e.kind == "menu" and e.shortcut]
    for i, e in enumerate(keep, 1):
        e.id = i
    return Snapshot(app={"name": snap.app.get("name", ""), "bundle_id": snap.app.get("bundle_id", "")}, window="", elements=keep, texts=[])


def wait_front(reader, path: str, name: str, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        f = reader.front() or {}
        if f.get("path") == path or f.get("name") == name:
            return True
        reader.pump(0.2)
    return False


def capture_app(reader, name: str, path: str, private: bool, log) -> int:
    sid = "app-" + slug(name)
    subprocess.run(["/usr/bin/open", "-a", path], capture_output=True, timeout=30)
    if not wait_front(reader, path, name, 14.0):
        log(f"  {sid}: did not come to the front")
        return 0
    cap = lambda: axtree.capture(reader, max_nodes=1500, budget_s=2.5)
    ready.wait_stable(cap, timeout_s=4.0, interval_s=0.5)
    snap = cap()
    saved = 0
    if private:
        snap = menus_only(snap)
    if len(snap.elements) >= 8:
        screens.save(snap, sid, "train", {"app": name, "auto": True, "menus_only": private})
        saved += 1
    log(f"  {sid}: {len(snap.elements)} elements" + (" (menus only)" if private else ""))
    if not private:
        before = ready.fingerprint(snap)
        keys.press("cmd+,")                              # the app's own settings window, when it has one
        reader.pump(1.4)
        f = reader.front() or {}
        if f.get("path") == path or f.get("name") == name:
            second = cap()
            if ready.fingerprint(second) != before and len([e for e in second.elements if e.kind != "menu"]) >= 4:
                screens.save(second, sid + "-settings", "train", {"app": name, "auto": True})
                saved += 1
                log(f"  {sid}-settings: {len(second.elements)} elements")
                keys.press("cmd+w")
                reader.pump(0.4)
    return saved


def explore(reader, name: str, path: str, n: int, log) -> int:
    """More states of one app: press its first tabs and sidebar rows, one at a time, and save
    each window that results. Only navigation inside the app: anything the safety gate would
    ask about is refused, nothing is typed."""
    from runtime.actions import parse_line
    from runtime.executor import Executor
    from runtime.safety import DenyAll, StopFlag
    sid = "app-" + slug(name)
    ex = Executor(reader, DenyAll(), StopFlag())
    cap = lambda: axtree.capture(reader, max_nodes=1500, budget_s=2.5)
    snap = cap()
    seen = {ready.fingerprint(snap)}
    labels = [e.label for e in snap.elements if e.kind in ("tab", "radio", "row") and e.enabled and e.label and not e.offscreen]
    saved = 0
    for label in dict.fromkeys(labels):
        if saved >= n:
            break
        now = cap()
        el = next((e for e in now.elements if e.label == label and e.kind in ("tab", "radio", "row")), None)
        if el is None:
            continue
        os.environ["FREEFALL_POINTER"] = "0"
        if ex.run(parse_line(f"press #{el.id}"), now, "en").status != "done":
            continue
        reader.pump(1.0)
        f = reader.front() or {}
        if not (f.get("path") == path or f.get("name") == name):
            break                                         # it took us out of the app: stop here
        after = cap()
        fp = ready.fingerprint(after)
        if fp in seen or len([e for e in after.elements if e.kind != "menu"]) < 4:
            continue
        seen.add(fp)
        saved += 1
        screens.save(after, f"{sid}-s{saved}", "train", {"app": name, "auto": True, "state": label[:40]})
        log(f"  {sid}-s{saved}: {len(after.elements)} elements")
    return saved


def capture_web(reader, limit: int, log) -> int:
    from runtime.executor import Executor
    from runtime.fast import is_private
    from runtime.safety import DenyAll, StopFlag
    with open(os.path.join(ROOT, "data", "sites.yaml"), encoding="utf-8") as f:
        sites = [s for s in yaml.safe_load(f) or [] if not s.get("private") and not is_private(s["url"], None)]
    have = {m["id"] for m, _ in screens.all_screens()}
    todo = [s for s in sites if f"web-{s['id']}" not in have and f"site-{s['id']}" not in have][:limit]
    safari = "/Applications/Safari.app"
    was = safari in running()
    os.environ["FREEFALL_BROWSER"] = "Safari"
    ex = Executor(reader, DenyAll(), StopFlag())
    subprocess.run(["/usr/bin/open", "-a", safari], capture_output=True, timeout=30)
    wait_front(reader, safari, "Safari", 10.0)
    import functools
    cap = functools.partial(axtree.capture, menus=True, max_nodes=1500, budget_s=2.5)
    saved = 0
    for s in todo:
        if not ex._navigate(safari, s["url"]):
            log("  the browser does not accept navigation: stopping the web part")
            break
        reader.pump(1.2)
        ready.wait_page(reader, functools.partial(axtree.capture, menus=False, max_nodes=900, budget_s=1.0),
                        timeout_s=6.0, min_web=8, interval_s=0.4)
        snap = cap(reader)
        web = [e for e in snap.elements if e.in_web]
        if len(web) >= 12:
            screens.save(snap, f"site-{s['id']}", "train", {"url": s["url"], "auto": True})
            saved += 1
        log(f"  site-{s['id']}: {len(web)} page elements" + ("" if len(web) >= 12 else " (skipped)"))
    if not was:
        quit_app(safari)
    return saved


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.capture_apps")
    ap.add_argument("--only", action="append")
    ap.add_argument("--web", type=int, default=0)
    ap.add_argument("--no-apps", action="store_true")
    ap.add_argument("--explore", type=int, default=0, help="also save up to this many more states per app (tabs, sidebar rows)")
    ap.add_argument("--minutes", type=float, default=25.0, help="stop starting new captures after this long")
    a = ap.parse_args(argv)
    cfg, log = plan(), lambda s: print(s, flush=True)
    skip = {slug(n) for n in cfg.get("skip") or []}
    private = {slug(n) for n in cfg.get("menus_only") or []}
    reader = axtree.make_reader()
    if not reader.trusted():
        print("Accessibility permission is missing", file=sys.stderr)
        return 2
    start, was, n = time.monotonic(), running(), 0
    have = {m["id"] for m, _ in screens.all_screens()}
    for name, path in ([] if a.no_apps else installed()):
        if (time.monotonic() - start) / 60 > a.minutes:
            log("out of time")
            break
        if slug(name) in skip or path in was or (a.only and not any(o.lower() in name.lower() for o in a.only)):
            continue
        is_private = slug(name) in private
        if "app-" + slug(name) in have and not a.only and not (a.explore and not is_private):
            continue
        try:
            if "app-" + slug(name) in have and a.explore:
                subprocess.run(["/usr/bin/open", "-a", path], capture_output=True, timeout=30)
                if not wait_front(reader, path, name, 14.0):
                    continue
                reader.pump(1.5)
            else:
                n += capture_app(reader, name, path, is_private, log)
            if a.explore and not is_private:
                n += explore(reader, name, path, a.explore, log)
        except Exception as e:  # noqa: BLE001  one app that misbehaves must not end the walk
            log(f"  app-{slug(name)}: {type(e).__name__}: {e}")
        finally:
            quit_app(path)
            subprocess.run(["/usr/bin/osascript", "-e", f'quit app "{name}"'], capture_output=True, timeout=15)
            reader.pump(0.4)
    if a.web and (time.monotonic() - start) / 60 < a.minutes:
        n += capture_web(reader, a.web, log)
    log(f"{n} screens saved in {(time.monotonic() - start) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
