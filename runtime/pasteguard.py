from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Protocol

from . import clipboard, pastecontrols
from . import lang as L
from .actions import Action
from .snapshot import Element, Snapshot
from .consent import Consent, Risk, action_fingerprint
from .result import DONE, FAILED, REFUSED, STALE, STOPPED, Result
from .stopflag import StopFlag

UNAVAILABLE = "the clipboard revision is unavailable"
CHANGED = "the clipboard changed after it was confirmed"
SECURE = "secure input became active before dispatch"
UNVERIFIED = "the paste target cannot be verified in a context menu"
NO_FOCUS = ("the screen showed no focused field to paste into: press or focus the field or document "
            "first, then paste, or name the field with paste #N")
DIALOG_OPEN = 'a {what} is open in this window{title}: act on the {what} first, or close it'
DETAIL_CHARS = 200                  # what the caller is told was pasted: enough to name it


@dataclass(frozen=True)
class PasteRevision:
    count: int = field(repr=False)

    def matches_current(self) -> bool:
        """Whether the clipboard still has this revision."""
        return clipboard.change_count() == self.count


@dataclass(frozen=True)
class PasteConfirmation:
    revision: PasteRevision | None
    has_credentials_confirmation: bool


def capture_revision() -> PasteRevision | None:
    """Capture the clipboard revision before asking about a paste."""
    count = clipboard.change_count()
    if count is None:
        return None

    return PasteRevision(count)


def fingerprint(action: Action, snapshot: Snapshot | None, risk: Risk,
                revision: PasteRevision | None) -> str:
    """Bind a confirmation fingerprint to a paste's clipboard revision."""
    if revision is None:
        return action_fingerprint(action, snapshot, risk)

    return action_fingerprint(action, snapshot, risk, clipboard_revision=revision.count)


def revision_is_current(revision: PasteRevision | None) -> bool:
    """Whether a bound paste revision is still current; None means nothing was bound."""
    return revision is None or revision.matches_current()


def is_paste_action(action: Action, element: Element | None = None,
                    snapshot: Snapshot | None = None) -> bool:
    """Whether the action pastes the clipboard, by verb, shortcut, control or activation."""
    return pastecontrols.is_paste_action(action, element, snapshot)


@dataclass(frozen=True)
class PasteRequest:
    action: Action
    element: Element | None
    snapshot: Snapshot | None
    risk: Risk | None


class PasteHost(Protocol):
    consent: Consent
    stop: StopFlag
    _ctx: threading.local

    def _ask(self, risk: Risk, lang_code: str) -> bool: ...

    def _focus(self, action: Action, element: Element, snapshot: Snapshot | None,
               risk: Risk | None) -> tuple[str | None, Result | None]: ...

    def _secure(self) -> bool: ...

    def _verify_input(self, element: Element | None, snapshot: Snapshot | None,
                      line: str) -> Result | None: ...

    def _send_shortcut(self, action: Action, risk: Risk | None) -> Result: ...


def _confirm_secure_paste(host: PasteHost, request: PasteRequest) -> Result | None:
    risk = request.risk
    if request.element is not None or not host._secure():
        return None
    if risk is not None and risk.kind == "credentials":
        return None

    action, snapshot = request.action, request.snapshot
    if getattr(host, "confirmer", None) == "direct":
        return Result(STALE, action.line(), "secure input changed", risk="credentials")
    lang_code = getattr(host._ctx, "lang", L.available()[0])
    effective = Risk("credentials", "")
    host.consent.clear()
    revision = capture_revision()
    if revision is None:
        return Result(STALE, action.line(), UNAVAILABLE, risk="credentials")

    expected = fingerprint(action, snapshot, effective, revision)
    if not host._ask(effective, lang_code):
        host.consent.clear()
        return Result(REFUSED, action.line(), "not confirmed", risk="credentials")

    host.consent.grant(expected, effective.kind)
    if host.stop.is_set():
        host.consent.clear()
        return Result(STOPPED, action.line())
    if not revision_is_current(revision):
        host.consent.clear()
        return Result(STALE, action.line(), CHANGED)

    if not host.consent.consume(fingerprint(action, snapshot, effective, revision), effective.kind):
        host.consent.clear()
        return Result(STALE, action.line())

    host._ctx.paste_confirmation = PasteConfirmation(revision, has_credentials_confirmation=True)
    return None


def _focused_element(snapshot: Snapshot | None) -> Element | None:
    if snapshot is None:
        return None

    return next((element for element in snapshot.elements if element.focused), None)


def _hides_paste_text(request: PasteRequest, field: Element) -> bool:
    return field.secure or (request.risk is not None and request.risk.kind == "credentials")


def _pasted_detail(request: PasteRequest, text: str) -> str:
    """What was pasted and where: the field's role and label, and the first words."""
    field = request.element if request.element is not None else _focused_element(request.snapshot)
    if field is None:
        return NO_FOCUS

    label = " ".join((field.label or "").split())
    where = f'{field.role} "{label}"' if label else field.role
    if _hides_paste_text(request, field):
        return f"pasted into {where}"
    if not text:
        if clipboard.holds_more_than_text():
            return f"pasted into {where}: a file or a picture, not a text"

        return f"pasted into {where}, but the clipboard holds no text"

    excerpt = " ".join(text.split())[:DETAIL_CHARS]

    return f'pasted {len(text)} characters into {where}: "{excerpt}"'


def _nowhere_to_paste(request: PasteRequest) -> bool:
    """A paste with no target and no focused field has nowhere to land: it is a failure, not a run.

    With no screen read it cannot be said that no field is focused, so the paste is left to run.
    """
    if request.element is not None or request.snapshot is None:
        return False
    if _focused_element(request.snapshot) is not None:
        return False

    return not is_context_paste(request.action, None, request.snapshot)


def perform_paste(host: PasteHost, request: PasteRequest) -> Result:
    """Paste the clipboard where focused or into a target, guarding risky revisions."""
    action = request.action
    text = clipboard.get()
    if action.verb == "paste" and not text and not clipboard.holds_more_than_text():
        return Result(FAILED, action.line(), "the clipboard is empty")
    if _nowhere_to_paste(request):
        return Result(FAILED, action.line(), NO_FOCUS)

    fallback = None
    if request.element is not None:
        fallback, refused = host._focus(action, request.element, request.snapshot, request.risk)
        if refused is not None:
            return refused

    if host.stop.is_set():
        return Result(STOPPED, action.line())

    refused = _confirm_secure_paste(host, request)
    if refused is not None:
        return refused

    changed = host._verify_input(request.element, request.snapshot, action.line())
    if changed is not None:
        return changed

    confirmation = getattr(host._ctx, "paste_confirmation", None)
    if confirmation is not None and not revision_is_current(confirmation.revision):
        return Result(STALE, action.line(), CHANGED, risk=request.risk.kind if request.risk else None)

    result = host._send_shortcut(action, request.risk)
    if result.status != DONE:
        return result

    result.fallback = fallback
    result.detail = _pasted_detail(request, text)
    return result


def is_context_paste(action: Action, element: Element | None = None,
                     snapshot: Snapshot | None = None) -> bool:
    """Whether a paste action targets or runs under an open context menu."""
    return pastecontrols.is_context_paste(action, element, snapshot)


def dispatch_preflight(host: PasteHost, request: PasteRequest) -> Result | None:
    """Recheck a paste before dispatch on paths that do not go through perform_paste."""
    action, element, snapshot, risk = request.action, request.element, request.snapshot, request.risk
    if not is_paste_action(action, element, snapshot):
        return None
    if is_paste_action(action) and not is_context_paste(action, element, snapshot):
        return None

    return dispatch_refused(host, action, risk, element, snapshot)


def dispatch_refused(host: PasteHost, action: Action, risk: Risk | None,
                     element: Element | None = None, snapshot: Snapshot | None = None) -> Result | None:
    """Recheck a paste's confirmed revision, secure state and focus immediately before its effect."""
    if not is_paste_action(action, element, snapshot):
        return None

    confirmation = getattr(host._ctx, "paste_confirmation", None)
    if confirmation is not None and not revision_is_current(confirmation.revision):
        kind = "credentials" if confirmation.has_credentials_confirmation else (risk.kind if risk else None)
        return Result(STALE, action.line(), CHANGED, risk=kind)
    if host._secure() and not (confirmation is not None and confirmation.has_credentials_confirmation):
        return Result(REFUSED, action.line(), SECURE, risk="credentials")
    if not pastecontrols.is_context_paste(action, element, snapshot):
        return None
    if not pastecontrols.has_verified_editable_focus(snapshot):
        return Result(REFUSED, action.line(), UNVERIFIED, risk=risk.kind if risk else None)
    return None


def keyboard_refused(element: Element | None, snapshot: Snapshot | None, line: str) -> Result | None:
    """Refuse the keyboard for an element that may be behind the dialog or sheet on top.

    A read scoped to the sheet, or a dialog read as its own window, holds only the dialog's own
    elements, so an element it names is inside it. A sheet that left the window under it in the
    same read does not, so an element from that read may be behind the sheet and cannot take keys.
    """
    if element is None or snapshot is None or snapshot.dialog != "sheet" or snapshot.scope == "sheet":
        return None

    title = f' "{snapshot.window}"' if snapshot.window else ""

    return Result(FAILED, line, DIALOG_OPEN.format(what="sheet", title=title))
