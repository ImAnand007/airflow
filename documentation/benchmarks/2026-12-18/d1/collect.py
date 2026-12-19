"""Pointing cases with a known answer, from real windows: the picture of a window and, for some of
its controls, the name accessibility gives them and the frame it gives them. Nothing leaves the Mac."""
import json
import random
import subprocess
import sys
import time

sys.path.insert(0, "<repo>")
from AppKit import NSRunningApplication  # noqa: E402

from runtime import axtree, vision  # noqa: E402

OUT = sys.argv[1]
KINDS = {"button", "link", "checkbox", "radio", "popup", "menubutton", "textfield", "searchfield", "switch", "disclosure", "row", "cell"}
random.seed(7)
reader = axtree.make_reader()


def pid_of(bundle: str) -> int:
    apps = NSRunningApplication.runningApplicationsWithBundleIdentifier_(bundle)
    return int(apps[0].processIdentifier()) if len(apps) else 0


def take(name: str, bundle: str, app_name: str) -> None:
    pid = pid_of(bundle)
    if not pid:
        print("not running:", bundle)
        return
    snap = axtree.capture(reader, app={"name": app_name, "bundle_id": bundle, "pid": pid}, menus=False)
    image, frame = vision.grab(pid)
    if image is None:
        print("no picture:", name)
        return
    picture = vision.to_pil(image).convert("RGB")
    wx, wy, ww, wh = frame
    seen: dict[str, list] = {}
    for e in snap.elements:
        label = " ".join((e.label or "").split())
        if e.kind not in KINDS or not (2 <= len(label) <= 40) or not e.frame or e.offscreen or not e.enabled:
            continue
        x, y, w, h = e.frame
        if w < 12 or h < 10 or x < wx or y < wy or x + w > wx + ww or y + h > wy + wh:
            continue
        seen.setdefault(label.lower(), []).append((label, e.kind, [(x - wx) / ww, (y - wy) / wh, w / ww, h / wh]))
    unique = [found[0] for found in seen.values() if len(found) == 1]
    random.shuffle(unique)
    targets = [{"label": label, "kind": kind, "frame": box} for label, kind, box in unique[:18]]
    picture.save(f"{OUT}/{name}.png")
    json.dump({"window": [ww, wh], "pixels": list(picture.size), "targets": targets}, open(f"{OUT}/{name}.json", "w"), ensure_ascii=False, indent=1)
    print(f"{name}: {len(targets)} targets of {len(unique)} unique named controls, picture {picture.size}")


def open_app(app: str, wait: float = 2.5) -> None:
    subprocess.run(["/usr/bin/open", "-a", app], capture_output=True)
    time.sleep(wait)


def chrome(url: str, wait: float = 6.0) -> None:
    subprocess.run(["/usr/bin/osascript", "-e", f'tell application "Google Chrome" to set URL of active tab of front window to "{url}"'], capture_output=True)
    time.sleep(wait)


open_app("Calculator"); take("calculator", "com.apple.calculator", "Calculator")
open_app("System Settings", 4.0); take("settings", "com.apple.systempreferences", "System Settings")
subprocess.run(["/usr/bin/open", "/Applications"], capture_output=True); time.sleep(2.5); take("finder-applications", "com.apple.finder", "Finder")
open_app("TextEdit"); subprocess.run(["/usr/bin/osascript", "-e", 'tell application "TextEdit" to make new document'], capture_output=True); time.sleep(1.5); take("textedit", "com.apple.TextEdit", "TextEdit")
open_app("Maps", 4.0); take("maps", "com.apple.Maps", "Maps")
subprocess.run(["/usr/bin/osascript", "-e", 'tell application "Google Chrome" to make new window', "-e", 'tell application "Google Chrome" to activate'], capture_output=True); time.sleep(1.5)
for name, url in (("web-wikipedia", "https://es.wikipedia.org/wiki/Argentina"), ("web-wikipedia-home", "https://www.wikipedia.org/"),
                  ("web-login", "https://the-internet.herokuapp.com/login"), ("web-form", "https://www.selenium.dev/selenium/web/web-form.html"),
                  ("web-apg", "https://www.w3.org/WAI/ARIA/apg/patterns/tabs/examples/tabs-automatic/"), ("web-mdn", "https://developer.mozilla.org/en-US/docs/Web/HTML")):
    chrome(url); take(name, "com.google.Chrome", "Google Chrome")
subprocess.run(["/usr/bin/osascript", "-e", 'tell application "Google Chrome" to close front window'], capture_output=True)
for app in ("Calculator", "System Settings", "Maps"):
    subprocess.run(["/usr/bin/osascript", "-e", f'tell application "{app}" to quit'], capture_output=True)
subprocess.run(["/usr/bin/osascript", "-e", 'tell application "TextEdit" to close every document saving no', "-e", 'tell application "TextEdit" to quit'], capture_output=True)
subprocess.run(["/usr/bin/osascript", "-e", 'tell application "Finder" to close front window'], capture_output=True)
