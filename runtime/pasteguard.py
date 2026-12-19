from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Protocol

from . import clipboard
from . import lang as L
from .actions import Action
from .axtree import Element, Snapshot
from .consent import Consent, Risk, action_fingerprint
from .result import DONE, FAILED, REFUSED, STALE, STOPPED, Result
from .stopflag import StopFlag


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
    lang_code = getattr(host._ctx, "lang", L.available()[0])
    effective = Risk("credentials", "")
    host.consent.clear()
    expected = action_fingerprint(action, snapshot, effective)
    if not host._ask(effective, lang_code):
        host.consent.clear()
        return Result(REFUSED, action.line(), "not confirmed", risk="credentials")

    host.consent.grant(expected, effective.kind)
    if host.stop.is_set() or not host.consent.consume(action_fingerprint(action, snapshot, effective), effective.kind):
        host.consent.clear()
        return Result(STOPPED if host.stop.is_set() else STALE, action.line())

    return None


def perform_paste(host: PasteHost, request: PasteRequest) -> Result:
    """Paste the clipboard where focused or into a target after focusing it."""
    action = request.action
    if not clipboard.get():
        return Result(FAILED, action.line(), "the clipboard is empty")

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

    result = host._send_shortcut(action, request.risk)
    if result.status == DONE:
        result.fallback = fallback

    return result
