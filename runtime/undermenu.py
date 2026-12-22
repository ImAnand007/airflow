from __future__ import annotations

from vendor.opendive.mac.tree import clean
from vendor.opendive.mac.walk import Limits, walk_window

from . import targetwindow

ONLY_THE_WINDOW = Limits(max_nodes=1)


def read_window(reader: targetwindow.WindowReader, pid: int) -> tuple[dict, dict]:
    """The title and the bare node of the window under an open menu, the only thing to act on meanwhile.

    The app is not asked what has the keyboard: it is the menu, and an app may leave that question
    without an answer until the menu closes."""
    window = targetwindow.window_of(reader, pid)[0]
    if window is None:
        return {"title": "", "tree": None}, {"nodes": 0}

    tree, stats = walk_window(reader.ax, window, ONLY_THE_WINDOW, keep_handles=True)

    return {"title": clean(reader.ax.attr(window, "AXTitle") or ""), "tree": tree}, stats
