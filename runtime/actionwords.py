from __future__ import annotations

VERBS = ("open_app", "press", "type", "key", "open_url", "open_path", "save", "draw", "note", "erase", "scroll", "drag",
         "copy", "copy_page", "paste", "select", "back", "forward", "tab", "focus", "read", "answer", "open",
         "confirm", "done", "wait", "menu", "select_text", "window", "look", "long", "run", "again",
         "steer", "remember", "place", "aim", "hit",
         "rename", "move_file", "copy_file", "make_folder", "trash", "list_folder")
# Verbs after which the element ids of the snapshot can no longer be trusted.
TREE_CHANGING = ("open_app", "press", "key", "open_url", "open_path", "save", "scroll", "drag",
                 "paste", "back", "forward", "tab", "open", "menu", "window", "run", "again",
                 "steer", "place", "aim", "hit")
# `scroll` takes one of these words, or a #N target (bring that element into view).
DIRECTIONS = ("down", "up", "top", "bottom")
# The verbs that take a bare word instead of a quoted argument, and the words they take.
SELECT_WORDS = ("all",)
TAB_WORDS = ("new", "close", "next", "previous")
# The word after an address in `open_url "https://..." tab`: open it in a new tab.
NEW_TAB_WORD = "tab"
# What a surface has to turn for `hit #3 350 729 green` to click it, as a person tells colors apart.
COLORS = ("red", "orange", "yellow", "green", "blue", "purple", "pink", "white", "gray", "black")
# Where the front window is put: the halves of its screen, all of it, or centred.
WINDOW_WORDS = ("left", "right", "full", "center")
