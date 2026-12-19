"""What the user is looking at when a command starts, for commands that depend on it."""
from __future__ import annotations

from .fast import config


def front_url(reader) -> str | None:
    """The URL of the page in the front browser window, when the front app is a browser."""
    try:
        app = reader.front() or {}
        if app.get("bundle_id") not in (config().get("browser_bundles") or []):
            return None
        el = reader.ax.app_element(app["pid"])
        win = reader.ax.attr_raw(el, "AXFocusedWindow") or reader.ax.attr_raw(el, "AXMainWindow")
        if win is None:
            return None
        doc = reader.ax.attr(win, "AXDocument")                 # Safari
        if isinstance(doc, str) and doc.startswith("http"):
            return doc
        stack, seen = [win], 0
        while stack and seen < 400:                             # Chromium: the web area carries the URL
            node = stack.pop()
            seen += 1
            raw = reader.ax.attrs(node, ["AXRole", "AXURL", "AXChildren"])
            if raw.get("AXRole") == "AXWebArea" and isinstance(raw.get("AXURL"), str) and raw["AXURL"].startswith("http"):
                return raw["AXURL"]
            stack.extend((raw.get("AXChildren") or [])[:25])
    except Exception:
        return None
    return None
