from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from runtime.binding import is_same_title
from runtime.placed import Mark, mark_lines
from runtime.snapshot import Element, Projection, Snapshot, projected_line, quote_field

Identity = tuple[str, str, str, bool]
Selection = Callable[[Snapshot, Projection], tuple[list[Element], list[str]]]

_STATE_FIELDS = ("enabled", "focused", "marked", "selected", "offscreen", "shortcut")
_VALUE_FIELDS = ("value", "value_range", "leaves", "place")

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
_TITLE_CHANGED = "The window title is now:"
_DIALOG_OPENED = "A dialog opened."
_DIALOG_CLOSED = "The dialog closed."
_DIALOG_CHANGED = "The dialog changed."
_MARKS_MOVED = "These changed, and this is all of them now:"
_NO_MARKS = "The page has no short texts or tiles at a place any more."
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
    selected_window: list[Element] | None = None
    placed: tuple[Mark, ...] | None = None      # every mark of the page, when any of them moved
    title: str | None = None                    # the new title, when the page changed its own


def identity(element: Element) -> Identity:
    """What makes an element the same thing across two readings of the screen."""
    return (element.kind, element.label, element.region, element.in_web)


def diff(before: Snapshot, after: Snapshot, private: bool = False, values: bool = True,
         select: Selection | None = None) -> Diff:
    """What changed between two readings of the same screen, over what a planner reads of it.
    private and values are the projection the whole screen would be sent under, so the delta never
    names a menu, element, text or value that the projection kept back. select reads each screen
    the way its full round would send it."""
    before_projection = Projection(private=private, values=values).for_snapshot(before)
    after_projection = Projection(private=private, values=values).for_snapshot(after)
    reader = _projected_readable if select is None else select
    before_elements, before_texts = reader(before, before_projection)
    after_elements, after_texts = reader(after, after_projection)
    selected_window = None
    if select is not None:
        selected_window = [element for element in after_elements
                           if not after_projection.is_skipped(element)]
    shows_items = after_projection.shows_values
    remaining = _indexed(before_elements, shows_items)
    added = []
    changed = []
    renumbered = False
    for key, new in _indexed(after_elements, shows_items).items():
        old = remaining.pop(key, None)
        if old is None:
            added.append(new)
            continue
        if _state_changed(old, new, after_projection.shows_values):
            changed.append((old, new))
        renumbered |= old.id != new.id

    return Diff(
        same_place=_same_place(before, after),
        added=added,
        removed=list(remaining.values()),
        changed=changed,
        renumbered=renumbered,
        texts_added=_text_surplus(before_texts, after_texts),
        texts_removed=after_projection.unsaid(_text_surplus(after_texts, before_texts), after_elements),
        dialog=(before.dialog, after.dialog),
        projection=after_projection,
        selected_window=selected_window,
        placed=after.placed if before.placed != after.placed else None,
        title=after.window if before.window != after.window else None,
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


def worth_it(d: Diff, after: Snapshot, ratio: float = 0.5, *, rendered: str | None = None,
             screen: str | None = None) -> bool:
    """Whether the difference is cheaper to send than the whole screen. Pass `rendered` to reuse a
    render the caller already built, so the same change is not serialized twice. Pass `screen` to
    compare against the screen text a full round sends instead of the whole projection."""
    text = render(d, after) if rendered is None else rendered
    if not text:
        return False
    if screen is not None:
        return len(text) < ratio * len(screen)
    return _is_compact(text, d.projection, after, ratio)


def _is_compact(rendered: str, projection: Projection, after: Snapshot, ratio: float) -> bool:
    length = -1
    for line in after.lines(projection):
        length += len(line) + 1
        if len(rendered) < ratio * length:
            return True
    return False


def _projected_readable(snapshot: Snapshot, projection: Projection) -> tuple[list[Element], list[str]]:
    """What a planner reads of one screen: its window elements, menu items and visible texts."""
    elements = projection.window(snapshot.elements) + projection.menu(snapshot.elements)
    return elements, projection.texts(snapshot.texts, elements)


def _indexed(elements: list[Element], shows_items: bool) -> dict[tuple[Identity, str, int], Element]:
    """Keep reading order and match repeated labels by the item they are in, then by occurrence."""
    indexed = {}
    counts: dict[tuple[Identity, str], int] = {}
    for element in elements:
        key = identity(element), element.item if shows_items else ""
        occurrence = counts.get(key, 0)
        indexed[*key, occurrence] = element
        counts[key] = occurrence + 1
    return indexed


def _state_changed(before: Element, after: Element, values: bool) -> bool:
    fields = _state_fields(values and not (before.secure or after.secure))
    return any(getattr(before, field) != getattr(after, field) for field in fields)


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
    return bool(key) and key == _app_key(after) and is_same_title(before, after)


def _app_key(snapshot: Snapshot) -> str:
    app = snapshot.app or {}
    return app.get("bundle_id") or app.get("name") or ""


def _change_lines(d: Diff) -> list[str]:
    values = d.projection.shows_values
    lines = [f"+ {projected_line(element, d.projection)}" for element in d.added]
    lines += [f"- {_line_without_id(element, d.projection)}" for element in d.removed]
    lines += [f"~ {projected_line(new, d.projection)}{_NOTE_GAP}(was: {_state_note(old, new, values)})"
              for old, new in d.changed]

    if d.title is not None and values:
        lines.append(f'{_TITLE_CHANGED} "{quote_field(d.title)}"')
    if d.texts_added or d.texts_removed:
        lines.append(_texts_line(d.texts_added, d.texts_removed))

    lines += _placed_lines(d)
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
    if field == "place":
        return f"at x {before.place[0]} y {before.place[1]}" if before.place else "no place"

    when_true, when_false = _BOOLEAN_NOTES[field]
    return when_true if getattr(before, field) else when_false


def _texts_line(texts_added: list[str], texts_removed: list[str]) -> str:
    parts = [f'+ "{quote_field(text)}"' for text in texts_added]
    parts += [f'- "{quote_field(text)}"' for text in texts_removed]
    return "texts: " + " | ".join(parts)


def _placed_lines(d: Diff) -> list[str]:
    if d.placed is None or not d.projection.shows_values:
        return []
    if not d.placed:
        return [_NO_MARKS]

    return [_MARKS_MOVED, *mark_lines(d.placed, quote_field)]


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

    window = d.selected_window if d.selected_window is not None else d.projection.window(after.elements)
    window_lines = [projected_line(element, d.projection) for element in window]
    return [_RENUMBERED, *window_lines]
