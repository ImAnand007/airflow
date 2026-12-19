"""The reference answers, made consistent before anything is trained or scored on them.

The commands were written by a teacher model, one screen at a time, and three of its habits
taught the selector the wrong thing or scored it unfairly:

- It often named the menu item when a control with the same name is in the window. Both do
  the same; the selector should touch the one the user can see, and an evaluation should
  accept either (`same_thing`).
- For a whole sum ("siete más ocho") it stopped at the last digit, so the selector learned
  not to press "=" (`close_sum`).
- Which screens are held out is decided in data/splits.yaml, not in each saved command.
"""
from __future__ import annotations

import os
import re

import yaml

from runtime import environment
from runtime.axtree import ROOT, Snapshot
from runtime.lang import fold

_ID = re.compile(r"#(\d+)")
_HELD: set | None = None


def heldout() -> set:
    global _HELD
    if _HELD is None:
        with open(os.path.join(ROOT, "data", "splits.yaml"), encoding="utf-8") as f:
            _HELD = {str(s) for s in (yaml.safe_load(f) or {}).get("heldout") or []}
    return _HELD


def is_held(screen_id: str) -> bool:
    """Whether a screen is kept out of training. An entry ending in `*` holds out every screen
    whose id starts with it: a whole app, with all its states."""
    if environment.variable("NO_HELDOUT") == "1":
        return False                   # the model that ships trains on every screen; it is measured by its sibling that did not
    held = heldout()
    return screen_id in held or any(h.endswith("*") and screen_id.startswith(h[:-1]) for h in held)


def keypad() -> dict:
    from runtime.fast import config
    return config().get("keypad") or {}


def tail(label: str) -> str:
    """The name a menu path ends in: "Visualización > Cronómetro" -> "cronometro"."""
    return fold(label.rsplit(" > ", 1)[-1]).strip()


def prefer_visible(snap: Snapshot, lines: list[str]) -> list[str]:
    """`press` on a menu item becomes `press` on the window control with the same name, when
    there is exactly one."""
    out = []
    for line in lines:
        m = _ID.search(line)
        el = snap.get(int(m.group(1))) if m and line.startswith("press ") else None
        if el is not None and el.kind == "menu":
            twins = [e for e in snap.elements if e.kind != "menu" and e.enabled and tail(e.label) == tail(el.label) != ""]
            if len(twins) == 1:
                line = f"press #{twins[0].id}"
        out.append(line)
    return out


def close_sum(snap: Snapshot, lines: list[str]) -> list[str]:
    """A whole operation on a keypad (digit ... operator ... digit) ends with the equals key."""
    cfg = keypad()
    equals = {fold(str(x)) for x in cfg.get("equals") or []}
    point = {fold(str(x)) for x in cfg.get("decimal") or []}
    eq = next((e for e in snap.elements if e.kind != "menu" and fold(e.label) in equals), None)
    if eq is None or len(lines) < 3 or not all(line.startswith("press #") for line in lines):
        return lines
    pressed = [snap.get(int(_ID.search(line).group(1))) for line in lines]
    if any(p is None for p in pressed) or pressed[-1].id == eq.id:
        return lines
    digit = lambda e: len(e.label) == 1 and e.label.isdigit()
    operators = [p for p in pressed if not digit(p) and fold(p.label) not in point]
    if digit(pressed[0]) and digit(pressed[-1]) and operators:
        return lines + [f"press #{eq.id}"]
    return lines


def fix(snap: Snapshot, lines: list[str]) -> list[str]:
    # The runtime asks about every risky action itself: a `confirm` line from the model does
    # nothing there, so the selector is not taught to write one.
    lines = [line for line in lines if not line.startswith("confirm ")]
    return close_sum(snap, prefer_visible(snap, lines))


def same_thing(snap: Snapshot, want: list[str], got: list[str]) -> bool:
    """Whether two answers do the same: equal lines, or presses on elements with the same name
    (a toolbar button and the menu item called the same)."""
    w, g = [x for x in want if x != "done"], [x for x in got if x != "done"]
    if len(w) != len(g):
        return False
    for a, b in zip(w, g):
        if a == b:
            continue
        ma, mb = _ID.search(a), _ID.search(b)
        if not (ma and mb) or a.split()[0] != b.split()[0] or a[ma.end():] != b[mb.end():]:
            return False
        ea, eb = snap.get(int(ma.group(1))), snap.get(int(mb.group(1)))
        if ea is None or eb is None or tail(ea.label) != tail(eb.label) or not tail(ea.label):
            return False
    return True
