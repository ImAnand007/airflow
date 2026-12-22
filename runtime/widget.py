from __future__ import annotations

from .controls import CHOICE_ROLES, NUMBER_ROLES, short_kind

# What a control holds that the planner reads after "=" and that runtime/progress/screen.py watches
# for a change: a field's text, a switch that is on, a slider's or a stepper's number, the option a
# pick list holds, the row or cell that is the selection. The report keeps a fingerprint, never the
# value itself, so nothing the user typed or chose is stored.
STATE_KINDS = frozenset({
    "textfield", "textarea", "radio", "checkbox", "switch", "slider", "stepper",
    "popup", "menubutton", "combobox", "tab", "row", "cell", "datefield",
})
# A menu button or a pop-up only opens a fixed list to pick from and never takes typed text; a
# combobox also accepts typing. The choices come from runtime/controls.py so the two cannot drift.
PICK_ONLY_KINDS = frozenset(short_kind(role) for role in CHOICE_ROLES)
NUMERIC_KINDS = frozenset(short_kind(role) for role in NUMBER_ROLES)


def is_stateful(kind: str) -> bool:
    """Whether a control's planner-visible state is watched for a change."""
    return kind in STATE_KINDS


def is_pick_only(kind: str) -> bool:
    """Whether a control only opens a fixed list to pick from and never takes typed text."""
    return kind in PICK_ONLY_KINDS


def is_numeric(kind: str) -> bool:
    """Whether a control moves by a number."""
    return kind in NUMERIC_KINDS
