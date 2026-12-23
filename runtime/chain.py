from __future__ import annotations

from typing import TYPE_CHECKING

from . import hosts
from . import target as command_target
from .actions import Action
from .asking import asks_only_to_close
from .binding import is_same_title
from .controlaction import is_editable_text
from .liveapps import same_app_path
from .result import DONE, Result
from .revision import is_same_one
from .snapshot import Element, Snapshot
from .surface import SURFACE_KIND

if TYPE_CHECKING:
    from .session_types import Report


STALE_CHAIN = "the destination changed before the next action"
HAS_KEYBOARD = "it already has the keyboard"
TEXT_VERBS = frozenset({"type", "paste"})
ACTS_ON_NOTHING = frozenset({"wait", "answer", "done"})


def repeat_key(action: Action, label: str | None) -> tuple:
    """Identify a line for the repeat guard: its verb, what it touches and what it does there."""
    return (action.verb, label, action.text, action.shape, action.start, action.end, action.dx, action.dy,
            action.target2, action.opens_in_new_tab)


def already_held(action: Action, snapshot: Snapshot) -> Result | None:
    """The answer to a line whose effect the screen already shows: a focus on the one control with the keyboard."""
    focused = [element.id for element in snapshot.elements if element.focused]
    if action.verb != "focus" or focused != [action.target]:
        return None

    return Result(DONE, action.line(), HAS_KEYBOARD)


def misses_a_new_field(before: Snapshot, fresh: Snapshot, action: Action, next_action: Action) -> bool:
    """Whether a text goes to a field of before a key that opened another one, which has the keyboard now.

    A plan cannot name a field that was not there yet: the text meant for a search box would go into the document.
    """
    if action.verb != "key" or next_action.verb not in TEXT_VERBS or next_action.target is None:
        return False

    known = [element.handle for element in before.elements]
    return any(element.focused and is_editable_text(element) and element.handle not in known
               for element in fresh.elements)


def ends_for_closed_window(report: Report) -> bool:
    """Stop before a read could escape the closed target window."""
    if not command_target.window_closed():
        return False

    is_done = bool(report.actions) and report.actions[-1].get("status") == DONE
    if is_done and asks_only_to_close(report.transcript, report.lang):
        report.finished = True
        return True

    report.stopped, report.error = True, command_target.WINDOW_CLOSED
    return True


def follows(before: Snapshot, fresh: Snapshot, action: Action, next_action: Action | None = None,
            opened: str | None = None, new_tab: bool = False) -> bool:
    """Whether a line that names no element id may run on this fresh read after `action`.

    Args:
        before: The screen the line was planned on.
        fresh: The screen read after `action` ran.
        action: The line that ran.
        next_action: The line that would run next, when one is known.
        opened: The app the executor targeted with `action`, when it recorded one.
        new_tab: Whether `action` reported a new tab it read back.

    Returns:
        True when the next line acts on nothing, or the fresh screen is still the place `action`
        was meant to reach.
    """
    if next_action is not None and next_action.verb in ACTS_ON_NOTHING:
        return True

    if action.verb == "open_app":
        return _opened_app(fresh, action.text, opened)
    if action.verb == "open_path":
        return not _same_app(before, fresh)
    if action.verb == "open_url":
        return _opened_page(before, fresh, action.text, opened, new_tab)

    return _same_app(before, fresh)


def _opened_page(before: Snapshot, fresh: Snapshot, text: str | None, opened: str | None,
                 new_tab: bool) -> bool:
    """Whether the requested page is in front in the app the line opened it in.

    A new tab is a document of its own: a fresh read that is still the document that was in front
    before the open is the old page, so nothing is chained into it.
    """
    if not _on_the_target_app(before, fresh, opened):
        return False
    if new_tab and fresh.binding == before.binding:
        return False

    return _page_on_the_requested_site(fresh, text)


def _page_on_the_requested_site(fresh: Snapshot, text: str | None) -> bool:
    if fresh.binding is None:
        return False

    address = (text or "").strip()
    if not address:
        return False

    return fresh.binding.url == address or is_same_site(fresh.binding.url, address)


def is_same_site(reported: str, requested: str) -> bool:
    """Whether two addresses name the same site, by host and by subdomain."""
    try:
        left = hosts.match_key(hosts.canonical_url_host(reported))
        right = hosts.match_key(hosts.canonical_url_host(requested))
    except ValueError:
        return False

    return left == right or left.endswith("." + right) or right.endswith("." + left)


def _on_the_target_app(before: Snapshot, fresh: Snapshot, opened: str | None) -> bool:
    """Whether the fresh screen is the app the action ran in, by the app in front or by what it opened."""
    if _same_app(before, fresh):
        return True
    if not opened or not fresh.app.get("pid"):
        return False

    return same_app_path(str(fresh.app.get("path") or ""), opened)


def _same_app(before: Snapshot, fresh: Snapshot) -> bool:
    if not fresh.app.get("pid"):
        return False

    return (before.app.get("pid"), before.app.get("bundle_id")) == (fresh.app.get("pid"), fresh.app.get("bundle_id"))


def _opened_app(fresh: Snapshot, text: str | None, opened: str | None) -> bool:
    if not fresh.app.get("pid"):
        return False

    path = str(fresh.app.get("path") or "")
    if opened:
        return same_app_path(path, opened)

    wanted = (text or "").strip()
    if not wanted.startswith("/"):
        return True

    return same_app_path(path, wanted)


def can_chain_points(before: Snapshot, after: Snapshot, action: Action) -> bool:
    """Check a point line on the surface it was planned on, after its own stroke changed the picture."""
    if action.target is None or action.start is None:
        return False
    if after.dialog or after.context_menu or before.scope != after.scope:
        return False
    if any(before.app.get(key) != after.app.get(key) for key in ("pid", "bundle_id")):
        return False
    if before.binding is None or before.binding != after.binding:
        return False
    if not is_same_title(before, after):
        return False

    return _same_surface(before, after, action.target) and _same_drop(before, after, action.target2)


def _same_surface(before: Snapshot, after: Snapshot, identifier: int) -> bool:
    first, second = before.get(identifier), after.get(identifier)
    if first is None or second is None or first.kind != SURFACE_KIND:
        return False

    return _same_control(first, second) and first.frame == second.frame


def _same_drop(before: Snapshot, after: Snapshot, identifier: int | None) -> bool:
    if identifier is None:
        return True

    first, second = before.get(identifier), after.get(identifier)

    return first is not None and second is not None and _same_control(first, second)


def _same_control(before: Element, after: Element) -> bool:
    if before.handle is not None:
        return before.handle == after.handle

    return is_same_one(before, after)
