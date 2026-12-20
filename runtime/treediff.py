from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from runtime.snapshot import Element, Projection, Snapshot, projected_line, quote_field

Identity = tuple[str, str, str, bool]

_STATE_FIELDS = ("enabled", "focused", "marked", "selected", "offscreen", "shortcut")
_VALUE_FIELDS = ("value", "value_range", "leaves")

_BOOLEAN_NOTES = {
    "enabled": ("enabled", "disabled"),
    "focused": ("focused", "not focused"),
    "marked": ("checked", "not checked"),
    "selected": ("selected", "not selected"),
    "offscreen": ("off screen", "on screen"),
}

_SAME_WINDOW = "Since the last step, in the same window:"
_NOTHING_CHANGED = "Nothing changed on the screen since the last step."
_SAME_IDS = "Everything else is as before, with the same ids."
_RENUMBERED = ("Everything else is as before, but renumbered: "
               "use only ids from this message and the list below.")
_DIALOG_OPENED = "A dialog opened."
_DIALOG_CLOSED = "The dialog closed."
_DIALOG_CHANGED = "The dialog changed."
_NOTE_GAP = " " * 12


@dataclass
class Diff:
    same_place: bool
    added: list[Element]
    removed: list[Element]
    changed: list[tuple[Element, Element]]
    renumbered: bool
    texts_added: list[str]
    texts_removed: list[str]
    dialog: tuple[str, str]
    projection: Projection


def identity(element: Element) -> Identity:
    """What makes an element the same thing across two readings of the screen."""
    return (element.kind, element.label, element.region, element.in_web)


def diff(before: Snapshot, after: Snapshot, private: bool = False, values: bool = True) -> Diff:
    """What changed between two readings of the same screen, over what a planner reads of it.
    private and values are the projection the whole screen would be sent under, so the delta never
    names a menu, element, text or value that the projection kept back."""
    before_projection = Projection(private=private, values=values).for_snapshot(before)
    after_projection = Projection(private=private, values=values).for_snapshot(after)
    before_elements = _readable(before, before_projection)
    after_elements = _readable(after, after_projection)
    before_groups = _group_by_identity(before_elements)
    after_groups = _group_by_identity(after_elements)
    matched_counts = _matched_counts(before_groups, after_groups)
    matched = _matched_pairs(after_elements, before_groups, matched_counts)

    return Diff(
        same_place=_same_place(before, after),
        added=_surplus(after_elements, matched_counts),
        removed=_surplus(before_elements, matched_counts),
        changed=[(old, new) for old, new in matched if _state_changed(old, new, after_projection.shows_values)],
        renumbered=any(old.id != new.id for old, new in matched),
        texts_added=_text_surplus(before_projection.texts(before.texts), after_projection.texts(after.texts)),
        texts_removed=_text_surplus(after_projection.texts(after.texts), before_projection.texts(before.texts)),
        dialog=(before.dialog, after.dialog),
        projection=after_projection,
    )


def render(d: Diff, after: Snapshot, max_lines: int = 120) -> str:
    """The few lines a planner reads to know what changed since the last step."""
    if not d.same_place:
        return ""

    changes = _change_lines(d)
    if not changes and not d.renumbered:
        return _NOTHING_CHANGED
    if len(changes) > max_lines:
        return ""

    return "\n".join([_SAME_WINDOW, *changes, *_closing_lines(d, after)])


def worth_it(d: Diff, after: Snapshot, ratio: float = 0.5, *, rendered: str | None = None) -> bool:
    """Whether the difference is cheaper to send than the whole screen. Pass `rendered` to reuse a
    render the caller already built, so the same change is not serialized twice."""
    text = render(d, after) if rendered is None else rendered
    return bool(text) and _is_compact(text, d.projection, after, ratio)


def _is_compact(rendered: str, projection: Projection, after: Snapshot, ratio: float) -> bool:
    return len(rendered) < ratio * len(after.render(projection))


def _readable(snapshot: Snapshot, projection: Projection) -> list[Element]:
    """What a planner reads of one screen: its window elements and its menu items."""
    return projection.window(snapshot.elements) + projection.menu(snapshot.elements)


def _group_by_identity(elements: list[Element]) -> dict[Identity, list[Element]]:
    groups: dict[Identity, list[Element]] = {}
    for element in elements:
        groups.setdefault(identity(element), []).append(element)
    return groups


def _matched_counts(before_groups: dict[Identity, list[Element]],
                    after_groups: dict[Identity, list[Element]]) -> dict[Identity, int]:
    return {key: min(len(before_groups.get(key, ())), len(after_groups.get(key, ())))
            for key in set(before_groups) | set(after_groups)}


def _matched_pairs(after_elements: list[Element], before_groups: dict[Identity, list[Element]],
                   matched_counts: dict[Identity, int]) -> list[tuple[Element, Element]]:
    pairs: list[tuple[Element, Element]] = []
    seen: dict[Identity, int] = {}
    for element in after_elements:
        key = identity(element)
        index = seen.get(key, 0)
        seen[key] = index + 1
        if index >= matched_counts.get(key, 0):
            continue
        pairs.append((before_groups[key][index], element))
    return pairs


def _surplus(elements: list[Element], matched_counts: dict[Identity, int]) -> list[Element]:
    surplus: list[Element] = []
    seen: dict[Identity, int] = {}
    for element in elements:
        key = identity(element)
        index = seen.get(key, 0)
        seen[key] = index + 1
        if index >= matched_counts.get(key, 0):
            surplus.append(element)
    return surplus


def _state_changed(before: Element, after: Element, values: bool) -> bool:
    return any(getattr(before, field) != getattr(after, field) for field in _state_fields(values and not (before.secure or after.secure)))


def _state_fields(values: bool) -> tuple[str, ...]:
    return _STATE_FIELDS + _VALUE_FIELDS if values else _STATE_FIELDS


def _text_surplus(older: list[str], newer: list[str]) -> list[str]:
    remaining = Counter(older)
    surplus: list[str] = []
    for text in newer:
        if remaining[text]:
            remaining[text] -= 1
        else:
            surplus.append(text)
    return surplus


def _same_place(before: Snapshot, after: Snapshot) -> bool:
    """Whether both readings are the same window of a known app. An app with no bundle id and no
    name is not a place a difference can be trusted against: the whole screen is sent instead."""
    key = _app_key(before)
    return bool(key) and key == _app_key(after) and before.window == after.window


def _app_key(snapshot: Snapshot) -> str:
    app = snapshot.app or {}
    return app.get("bundle_id") or app.get("name") or ""


def _change_lines(d: Diff) -> list[str]:
    values = d.projection.shows_values
    lines = [f"+ {projected_line(element, d.projection)}" for element in d.added]
    lines += [f"- {_line_without_id(element, d.projection)}" for element in d.removed]
    lines += [f"~ {projected_line(new, d.projection)}{_NOTE_GAP}(was: {_state_note(old, new, values)})"
              for old, new in d.changed]

    if d.texts_added or d.texts_removed:
        lines.append(_texts_line(d.texts_added, d.texts_removed))

    dialog_line = _dialog_line(d.dialog)
    if dialog_line:
        lines.append(dialog_line)

    return lines


def _line_without_id(element: Element, projection: Projection) -> str:
    return projected_line(element, projection).split(" ", 1)[1]


def _state_note(before: Element, after: Element, values: bool) -> str:
    notes = [_field_note(field, before) for field in _state_fields(values and not (before.secure or after.secure))
             if getattr(before, field) != getattr(after, field)]
    return ", ".join(notes)


def _field_note(field: str, before: Element) -> str:
    if field == "shortcut":
        return "different shortcut"
    if field == "value":
        return f'= "{quote_field(before.value)}"' if before.value else "no value"
    if field == "value_range":
        return f"range {quote_field(before.value_range)}" if before.value_range else "no range"
    if field == "leaves":
        return f"-> {quote_field(before.leaves)}" if before.leaves else "no link target"

    when_true, when_false = _BOOLEAN_NOTES[field]
    return when_true if getattr(before, field) else when_false


def _texts_line(texts_added: list[str], texts_removed: list[str]) -> str:
    parts = [f'+ "{quote_field(text)}"' for text in texts_added]
    parts += [f'- "{quote_field(text)}"' for text in texts_removed]
    return "texts: " + " | ".join(parts)


def _dialog_line(dialog: tuple[str, str]) -> str:
    before, after = dialog
    if before == after:
        return ""
    if not before:
        return _DIALOG_OPENED
    if not after:
        return _DIALOG_CLOSED
    return _DIALOG_CHANGED


def _closing_lines(d: Diff, after: Snapshot) -> list[str]:
    if not d.renumbered:
        return [_SAME_IDS]

    window_lines = [projected_line(element, d.projection) for element in d.projection.window(after.elements)]
    return [_RENUMBERED, *window_lines]
