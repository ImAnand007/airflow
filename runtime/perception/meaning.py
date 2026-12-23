from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from .. import strictness
from ..actions import Action
from ..clipboard_shortcuts import normalized_keys
from ..consent import selected_rows
from ..progress.edits import TOGGLES
from ..redrawn import carried
from ..revision import is_same_one, is_same_window, located
from ..risklabels import writes_a_document
from ..safety import classify, is_erase
from ..snapshot import Element, Snapshot
from ..widget import is_numeric
from . import editor, submit

if TYPE_CHECKING:
    from ..desktopstate.guard import StructuralGuard, StructuralReads
    from .inplace import PlaceCheck

MAX_READS = 4
TEXT_VERBS = frozenset({"type", "paste"})
PRESSING_VERBS = frozenset({"press", "open", "menu"})     # what these do is the same on a control drawn again
SELECTING_VERBS = frozenset({"select", "select_text"})
KEYBOARD_VERBS = SELECTING_VERBS | {"key", "type", "save", "copy", "scroll"}
CONTROL_VERBS = frozenset({"press", "open", "menu", "focus", "type", "select_text"})
WINDOW_VERBS = frozenset({"scroll", "back", "forward", "tab", "window", "copy_page", "erase"})     # wherever the keyboard is
LIVE_KEYBOARD_VERBS = KEYBOARD_VERBS | WINDOW_VERBS | {"paste"}
LIVE_CONTROL_VERBS = CONTROL_VERBS | {"scroll", "drag", "paste", "copy", "draw", "note"}
READ_ERRORS = (AttributeError, OSError, RuntimeError, TypeError, ValueError)


@dataclass
class Rereads:
    read: Callable[[], Snapshot]
    _unsettled: Snapshot | None = field(default=None, init=False)

    def __call__(self) -> Snapshot:
        """Read the window, and keep the read for whoever judges the line after the first rule."""
        self._unsettled = None
        self._unsettled = self.read()

        return self._unsettled

    def take(self) -> Snapshot | None:
        """The read that the first rule took and did not settle on, given once."""
        taken, self._unsettled = self._unsettled, None

        return taken


@dataclass(frozen=True)
class Recheck:
    guard: StructuralGuard
    reads: StructuralReads | None
    read: Callable[[], Snapshot]
    stopped: Callable[[], bool]
    last: Action | None = None     # the step of this same reply that ran just before, whose effect may still be arriving
    is_in_place: PlaceCheck | None = None     # asks the app for the one control of a line, not for the whole window
    taken: Snapshot | None = None             # the read that the first rule took and did not settle on

    def settled(self, action: Action, snapshot: Snapshot) -> Snapshot | None:
        """Read again until the action means the same on two reads in a row, or None when it no longer does.

        An app that changed while it was read is read once more, unless what the line acts on is in place after it. The
        read handed on is only believed when that is asked, and one where the line means another thing is not used: the
        app may have been busy.
        """
        previous, first = snapshot, 0
        if self.taken is not None and _still_applies(action, snapshot, self.taken, self.last):
            self.guard.arm(self.taken, self.reads)
            if self._is_settled_in_place(action, snapshot, self.taken):
                return self.taken
            previous, first = self.taken, 1

        for number in range(first, MAX_READS):
            try:
                fresh = self.read()
            except READ_ERRORS:
                return None
            if self.stopped() or not _still_applies(action, snapshot, fresh, self.last):
                return None

            self.guard.arm(fresh, self.reads)
            is_quiet = self.last is None and self.guard.rejection() in ("", "content")
            if (number or is_quiet) and _still_applies(action, previous, fresh, None):
                return fresh
            if self._is_settled_in_place(action, snapshot, fresh):
                return fresh
            previous = fresh

        return None

    def _is_settled_in_place(self, action: Action, snapshot: Snapshot, fresh: Snapshot) -> bool:
        if self.last is not None or self.is_in_place is None or strictness.is_strict():
            return False

        return self.is_in_place(located(action, snapshot, fresh), fresh) and not self.stopped()


def _still_applies(action: Action, before: Snapshot, after: Snapshot, last: Action | None) -> bool:
    before = carried(before, after) if action.verb in PRESSING_VERBS else before
    reads = (action, before), (located(action, before, after), after)
    if not _has_app(before, after) or not all(_is_plain(*read, last) and _has_known_effect(*read, last) for read in reads):
        return False
    if action.target is None and before.is_windowless:
        return action.verb == "key" and after.is_windowless
    if last is not None and last.verb in SELECTING_VERBS:
        before = _with_words_selected(last, before, after)
    elif action.target is None and last is not None:
        if classify(action, before) is not None:
            return _is_same_field(before, after) and _is_same_keyboard(before, after)
        return _is_same_field(before, after) if last.verb == "type" or _presses_enter(action) else True
    if action.target is None and action.verb in WINDOW_VERBS and not strictness.is_strict():
        return _is_same_view(before, after)

    return _is_same_place(before, after) and (
        _is_same_keyboard(before, after) if action.target is None else _are_same_controls(action, before, after))


def _with_words_selected(last: Action, before: Snapshot, after: Snapshot) -> Snapshot:
    """The earlier read as selecting words leaves it: the keyboard in their text, and off a format they do not have."""
    turned_off = {element.handle for element in after.elements if element.kind in TOGGLES and not element.selected}

    return replace(before, elements=[
        replace(element, focused=element.focused if last.target is None else element.id == last.target,
                selected=element.selected and element.handle not in turned_off) for element in before.elements])


def _is_plain(action: Action, snapshot: Snapshot, last: Action | None) -> bool:
    """Whether the effect depends only on where it lands: no point of a picture, no strict editor rule."""
    if action.verb not in _verbs(action) or action.start is not None:
        return False
    if is_erase(action) and strictness.is_strict():
        return False
    is_in_a_page = _is_in_a_page(snapshot)
    is_free = not (strictness.is_strict() or _follows_a_text(last)) or _ends_a_line_of_a_document(action, snapshot)
    if not is_free and (editor.names_textarea(action, snapshot) or _presses_enter(action) and is_in_a_page):
        return False

    return not _failed(snapshot)


def _verbs(action: Action) -> frozenset[str]:
    """The verbs that may run on a newer read. With the strict gates on, none that moves or shows anything else."""
    if strictness.is_strict():
        verbs = KEYBOARD_VERBS if action.target is None else CONTROL_VERBS
        return verbs if action.target2 is None else frozenset()

    return LIVE_KEYBOARD_VERBS if action.target is None else LIVE_CONTROL_VERBS


def _has_known_effect(action: Action, snapshot: Snapshot, last: Action | None) -> bool:
    """Whether a line can only do what it was planned to, whatever moves around it: a purchase on a page of prices.

    An erase takes the rows the planner saw selected, never the ones that a step before it may have selected, and
    nothing is sent after a text that was not seen to arrive.
    """
    risk = classify(action, snapshot)
    if risk is None or strictness.is_strict():
        return risk is None
    if risk.kind == "delete" and action.target is None:
        return last is None and bool(selected_rows(snapshot))

    return action.target is not None or not _follows_a_text(last)


def _follows_a_text(last: Action | None) -> bool:
    return last is not None and last.verb in TEXT_VERBS


def _presses_enter(action: Action) -> bool:
    return action.verb == "key" and normalized_keys(action.text or "").rsplit("+", 1)[-1] == "enter"


def _is_in_a_page(snapshot: Snapshot) -> bool:
    return any(element.in_web for element in _focused(snapshot))


def _ends_a_line_of_a_document(action: Action, snapshot: Snapshot) -> bool:
    """Whether a bare Enter goes to a document or a sheet of a page, where it sends nothing."""
    return submit.is_enter(action) and _is_in_a_page(snapshot) and all(
        writes_a_document(element, snapshot.elements) for element in _focused(snapshot))


def _failed(snapshot: Snapshot) -> bool:
    window = snapshot.stats.get("window")
    has_error = isinstance(window, dict) and bool(window.get("error")) and not snapshot.is_windowless

    return bool(snapshot.stats.get("error")) or has_error


def _has_app(before: Snapshot, after: Snapshot) -> bool:
    return bool(after.app.get("pid")) and all(before.app.get(key) == after.app.get(key) for key in ("pid", "bundle_id"))


def _is_same_view(before: Snapshot, after: Snapshot) -> bool:
    return (is_same_window(before, after) and before.binding is not None and before.binding.window is not None
            and (before.dialog, before.scope, before.context_menu) == (after.dialog, after.scope, after.context_menu))


def _is_same_place(before: Snapshot, after: Snapshot) -> bool:
    return _is_same_view(before, after) and _are_same(selected_rows(before), selected_rows(after))


def _is_same_field(before: Snapshot, after: Snapshot) -> bool:
    """Whether the keyboard stayed where the last step left it; the text it typed may still be arriving."""
    return (is_same_window(before, after) and before.dialog == after.dialog
            and _are_same(_focused(before), _focused(after)))


def _is_same_keyboard(before: Snapshot, after: Snapshot) -> bool:
    planned, current = _focused(before), _focused(after)

    return _are_same(planned, current) and [field.value for field in planned] == [field.value for field in current]


def _focused(snapshot: Snapshot) -> list[Element]:
    return [element for element in snapshot.elements if element.focused]


def _are_same_controls(action: Action, before: Snapshot, after: Snapshot) -> bool:
    """Whether every control a line names is as it was planned. A text goes to its own field wherever the keyboard is."""
    now = located(action, before, after)
    numbers = [(action.target, now.target), (action.target2, now.target2)][:1 + (action.target2 is not None)]
    is_kept = all(_is_same_control(before.get(number), after.get(number_now)) for number, number_now in numbers)

    return is_kept and (action.verb != "type" or not strictness.is_strict() or _is_same_keyboard(before, after))


def _is_same_control(planned: Element | None, current: Element | None) -> bool:
    if planned is None or current is None or planned.handle is None or not current.enabled:
        return False
    if planned.secure and strictness.is_strict():
        return False

    return is_same_one(planned, current) and _state(planned) == _state(current)


def _state(element: Element) -> tuple[object, ...]:
    """What a control holds. The number of a slider may move by itself, as the one of a song that plays."""
    is_moving = is_numeric(element.kind) and not strictness.is_strict()

    return element.selected, element.marked, "" if is_moving else element.value


def _are_same(before: list[Element], after: list[Element]) -> bool:
    return len(before) == len(after) and all(
        old.handle is not None and is_same_one(old, new) for old, new in zip(before, after, strict=True))
