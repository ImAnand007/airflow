"""Check the current target and execute one action on the Mac."""
from __future__ import annotations

import subprocess
import threading
import time
from contextlib import nullcontext
from dataclasses import replace

from vendor.opendive.mac import tree as T

from . import apps, backgroundedit, capabilities, chain, clipboard, controlaction, copydispatch, copyguard, savepanel
from . import clipboard_shortcuts, environment, handback, host, keys, liveapps
from .background import Events, Ports, Request, as_result, deliver, key_request, press_request, scroll_request, typing_request, verify
from . import lang as L, livecontrol, me, pasteguard, pointrules, seencheck, selection as text_selection, surface
from . import target as command_target, targetwindow, vision
from .actions import Action
from .axtree import Element, Snapshot, quote_field, safety_rules
from . import canvasedit, drawing, pointwords
from .consent import focus_matches, selection_matches
from .controls import CHOICE_ROLES, reports_enabled, reports_focused
from .droprisk import grip, offset_matches
from .finderguard import FinderGuard, FinderScreen
from .host import input_mode
from .host.base import DEFAULT_CLICK_SETTLE_SECONDS
from .host.window_script import browser_scripting_kind as _browser_scripting_kind
from .host.window_script import is_chromium_loading, navigate_current_tab, navigate_new_tab, run_window_script, window_script
from .result import DONE, DRY, FAILED, NOOP, REFUSED, Result, STALE, STOPPED, plain_open_detail
from .safety import ActionPolicy, Consent, DenyAll, Risk, StopFlag, action_fingerprint, classify, is_erase
from .safety import question as risk_question
from .pageedge import FrontPage, scroll_page
from .scroll import Scroller
from .scroll_target import compute_scroll_zone
from .window_action import move_window

AX_CANNOT_COMPLETE, AX_INVALID_ELEMENT = -25204, -25202
AX_ACTION_UNSUPPORTED = -25206
# The player controls a video page answers with its own key, and the Mac's media key each falls
# back to when no page in front has that control (data/sites.yaml: player_keys).
PLAYER_CONTROLS = {
    "playpause": ("play", "playpause"),
    "player.pause": ("play", "playpause"),
    "player.resume": ("play", "playpause"),
    "player.mute": ("mute", "mute"),
    "player.unmute": ("mute", "mute"),
    "player.next": ("next", "next"),
    "player.fullscreen": ("fullscreen", None),
    "player.windowed": ("fullscreen", None),
    "player.forward": ("forward", None),
    "player.backward": ("backward", None),
    "player.captions": ("captions", None),
    "player.restart": ("restart", None),
    "player.faster": ("faster", None),
    "player.slower": ("slower", None),
    "player.theater": ("theater", None),
}
# A page's key is a switch: pressed on a video that is already paused, "pause" would start it.
# These lines ask for a state, and the key is pressed only when the page's player is not in it
# already (data/sites.yaml: player_states, the names its buttons have in each state).
PLAYER_WANTS = {"player.pause": "paused", "player.resume": "playing", "player.mute": "muted", "player.unmute": "unmuted",
                "player.fullscreen": "fullscreen", "player.windowed": "windowed"}

# What each verb that is only a keyboard shortcut presses. Data, not code, because the keys of
# another operating system are not these.
SHORTCUTS = {"copy": "cmd+c", "paste": "cmd+v", "select all": "cmd+a", "back": "cmd+[",
             "forward": "cmd+]", "tab new": "cmd+t", "tab close": "cmd+w",
             "tab next": "ctrl+tab", "tab previous": "ctrl+shift+tab"}

# The verbs that act on one element and must not act on one that changed since it was read.
def axtree_rules() -> dict:
    """data/safety.yaml, through the reader's cache."""
    from . import axtree
    return axtree.safety_rules()


_ELEMENT_VERBS = ("press", "type", "paste", "focus", "open", "menu", "select_text", "drag")

# How long an element's own menu is given to appear after it was asked for.
MENU_WAIT_S = 0.8
MENU_POLL_S = 0.05
MENU_ANCESTORS = 6          # how far up from the element the open menu is looked for
MENU_NONE_AT_POINT = "no readable menu appeared at that point; the same items may be in the menu bar"
WINDOW_ANCESTORS = 16       # how far up from an element its enclosing window is looked for
FOCUS_ANCESTORS = 16        # how far up from the app's focused element the read's own is looked for
# How long words that were just typed are given to show up in the text they were typed into.
TEXT_ARRIVES_S = 0.8
# Seconds an opened app is given to reach the front, and to finish loading.
FRONT_WAIT_S, LOAD_WAIT_S = 8.0, 3.0

# A plain `copy` is an asynchronous request to the app: the pasteboard changes a moment later.
CLIPBOARD_WAIT_S = 0.3
CLIPBOARD_POLL_S = 0.02
COPY_DETAIL_CHARS = 200     # what the caller is told was copied: enough to name it, not the whole page
FIELD_DETAIL_CHARS = 80     # what the caller is told a written field now holds: enough to name it


def _mac_windows(reader):
    """The real Mac's window collaborator, imported lazily so tests never load AppKit."""
    from .mac_windows import MacWindows
    return MacWindows(reader)


def _mark_ms(name: str) -> float | None:
    """How long a mark stays on screen, from data/fast.yaml: marks."""
    from .fast import config
    value = (config().get("marks") or {}).get(name)
    return None if value is None else float(value)


def _missing_detail(missing: me.Missing) -> str:
    """What the user is told when a plan names data their me.yaml does not have."""
    if missing.name.startswith("secret."):
        return "no password was said"
    return f"nothing is known for {{{missing.name}}}: add it to me.yaml"


class Executor:
    review = None
    scroller: Scroller | None = None    # made on the first scroll; a test puts a fake here
    point_origin: list[float] | None = None   # the picture's corner this turn's points are counted from

    def __init__(self, reader, confirmer: ActionPolicy | None = None, stop: StopFlag | None = None,
                 dry_run: bool = False, overlay=None, takeover=None, windows=None,
                 read_point: pointrules.ReadPoint | None = None, input_device: host.Input | None = None):
        self.reader = reader
        self.read_point = read_point
        self.input_device = input_device
        if not dry_run:
            keys.warm()                               # the system's functions, looked up once, before any thread acts
        self.confirmer = confirmer or DenyAll()
        self.stop = stop or StopFlag()
        self.dry_run = dry_run
        self.overlay = overlay
        self.takeover = takeover         # runtime.takeover.TakeoverWatcher: the user's hand stops the agent
        self.windows = windows           # runtime.windows.Windows: the double a test gives it, or the Mac's
        self.consent = Consent()         # one yes, for one exact action, spent once
        self._ctx = threading.local()    # per call: the fast path's thread and the main one both run actions
        self.browser: str | None = None  # the browser this command opened: open_url goes there
        self.last_opened: str | None = None
        self.vault = None                # the user's own data and this utterance's secrets, when there are any

    def _pointer_input(self) -> host.Input:
        return self.input_device if self.input_device is not None else host.current().input

    # ---------------------------------------------------------------- public
    def _acted_on(self, snap: Snapshot | None) -> str | None:
        """The app the next events are for: the one that was read, or with no read the one in front."""
        if snap is not None:
            bundle_id = (snap.app or {}).get("bundle_id")
        elif self.dry_run:
            return None
        else:
            front = command_target.actual_front(self.reader)
            bundle_id = front.get("bundle_id") if isinstance(front, dict) else None

        return bundle_id if isinstance(bundle_id, str) and bundle_id else None

    def run(self, action: Action, snap: Snapshot | None, lang_code: str, wait: bool = True, *,
            drawing_edit: drawing.Destination | None = None) -> Result:
        """wait=False returns once the launch is requested; wait_front then runs from the main thread."""
        previous_text = getattr(self._ctx, "text", None)
        self._ctx.wait, self._ctx.lang, self._ctx.text = wait, lang_code, None
        self._ctx.brought_forward = False
        self._ctx.handback = None
        self._ctx.paste_confirmation = None
        self._ctx.drawing_edit = drawing_edit
        acting_token = input_mode.acting_on(self._acted_on(snap))
        t0 = time.perf_counter()
        try:
            r = self._run(action, snap, lang_code)
        finally:
            self._ctx.drawing_edit = None
            self._ctx.text = previous_text
            try:
                self._give_front_back()
            finally:
                input_mode.restore(acting_token)
        if snap is not None and action.target is not None:
            element = snap.get(action.target)
            if element is not None:
                r.label = " ".join((element.label or "").split())
        if snap is not None and (snap.app or {}).get("name"):
            r.app = str((snap.app or {}).get("name"))
        if r.ok:
            r.target_app = getattr(command_target.current(), "path", "")
        if r.ok and getattr(self._ctx, "brought_forward", False):
            r.detail = (r.detail + "; " if r.detail else "") + "brought to the front for this"
        r.ms = round((time.perf_counter() - t0) * 1e3, 1)
        if not self.dry_run and action.verb not in ("done", "wait", "read", "look", "answer", "draw", "note", "erase", "confirm"):
            from . import axtree
            axtree.forget_menus()                     # what was just done may have changed what the menus offer
        return r

    def _ask(self, risk: Risk, lang_code: str) -> bool:
        """Apply the current policy and pause takeover only for a prompt."""
        if self.stop.is_set():
            return False

        if self.confirmer == "direct":
            return True

        question = risk_question(risk, lang_code)
        pause = getattr(self.takeover, "paused", None)
        with pause() if pause is not None else nullcontext():
            if self.stop.is_set():
                return False
            return self.confirmer.ask(question, risk, lang_code)

    def _resolve_text(self, a: Action, el, line: str) -> Result | None:
        """Fill placeholders before typing; secrets need a password field, and unanswered ones fail."""
        if self.vault is None or a.text is None or "{" not in a.text:
            return None
        try:
            filled, used_secret = self.vault.fill(a.text)
        except me.Missing as missing:
            return Result(FAILED, line, _missing_detail(missing))
        if used_secret and not self._password_field(el):
            return Result(FAILED, line, "a password is only typed into a password field")
        self._ctx.text = filled
        return None

    def _password_field(self, el) -> bool:
        """Whether the keyboard is in a password field now: the element is secure, or the system
        says secure input is on."""
        return bool((el is not None and el.secure) or self._secure())

    def _key_process(self) -> int | None:
        """The process keys go to: the target's when its app is behind another one, else None for
        the session stream, which is whatever has the keyboard."""
        pinned = command_target.current() if command_target.is_target_behind(self.reader) else None
        return None if pinned is None else pinned.pid

    def _press(self, combo: str) -> bool:
        pid = self._key_process()
        if pid is None:
            return keys.press(combo, should_stop=self.stop.is_set)
        return keys.press(combo, should_stop=self.stop.is_set, pid=pid)

    def _type_text(self, text: str) -> bool:
        pid = self._key_process()
        if pid is None:
            return keys.type_text(text, chunk=self._typing_chunk(), should_stop=self.stop.is_set)
        return keys.type_text(text, chunk=self._typing_chunk(), should_stop=self.stop.is_set, pid=pid)

    def _opens_in_background(self) -> bool:
        """Whether what is opened must not take the screen from the app the user is in."""
        return command_target.is_target_behind(self.reader)

    def _pointer_allowed(self, line: str) -> Result | None:
        """None when the pointer may act, or the result to give back when it may not."""
        if self.stop.is_set():
            return Result(STOPPED, line)
        if not command_target.is_target_behind(self.reader):
            return None
        if not command_target.brings_window_forward():
            return Result(FAILED, line, "this needs the window in front")
        pinned = command_target.current()
        if pinned is None:
            return Result(FAILED, line, "the window could not be brought to the front")
        if self._front_is_the_target_app():
            return Result(FAILED, line, "this needs the window in front")
        taken = handback.remember(self.reader, pinned.pid, self._background_pointer)
        if taken is None:
            return Result(FAILED, line, "the window could not be brought to the front")
        self._ctx.handback = taken
        if self.stop.is_set():
            self._ctx.handback = None
            return Result(STOPPED, line)
        if not pinned.bring_forward(self.reader):
            return Result(FAILED, line, "the window could not be brought to the front")
        self._ctx.brought_forward = True
        return None

    def _hardware_input_allowed(self, line: str) -> Result | None:
        """None when keys may be posted, or the result when hardware input needs the target in front."""
        if not keys.is_hardware_app() or not command_target.is_target_behind(self.reader):
            return None
        return self._pointer_allowed(line)

    def _front_is_the_target_app(self) -> bool:
        """Whether the target app is already in front in another window, which cannot be given back."""
        pinned = command_target.current()
        return pinned is not None and pinned.in_front(self.reader)

    _background_pointer: handback.Pointer = keys
    pid_events: Events | None = None            # the pid-routed events bridge; tests put a fake here

    def _deliver_in_target(self, line: str, request: Request | None) -> Result | None:
        if request is None or self.pid_events is None or not command_target.is_target_behind(self.reader):
            return None
        return as_result(deliver(request, Ports(self.reader.ax, self.reader, self.pid_events, self.stop.is_set)), line)

    def _give_front_back(self) -> None:
        """After an action that brought the target forward, whatever its outcome: the user's app
        gets the front back and the pointer goes back where the user left it."""
        taken = getattr(self._ctx, "handback", None)
        self._ctx.handback = None
        if taken is not None and not self.stop.is_set():
            handback.give_back(self.reader, taken, self._background_pointer)

    # ---------------------------------------------------------------- internals
    def _window_gone_refusal(self, a: Action, line: str) -> Result | None:
        """The refusal when the command's window is gone, except a key the app itself can still take.

        A `key` with no element is addressed to the target app, and pressing the app's own shortcut
        is how a new window is made: it is sent while the app is in front. A line that names an
        element of the closed window is still refused.
        """
        pinned = command_target.current()
        if pinned is not None and pinned.is_alive(self.reader):
            return None
        if pinned is None and not command_target.window_closed():
            return None
        gone = pinned if pinned is not None else command_target.closed_app()
        if gone is not None and self._key_reaches_the_app(a, gone):
            return None
        if pinned is not None:
            command_target.mark_closed()
        return Result(FAILED, line, command_target.WINDOW_CLOSED)

    def _key_reaches_the_app(self, a: Action, app: command_target.Target) -> bool:
        """Whether a key with no element is still sent to the target app: it is alive and in front."""
        if a.verb != "key" or a.target is not None or liveapps.app_exited(self.reader, app.pid):
            return False
        return app.in_front(self.reader)

    def _run(self, a: Action, snap: Snapshot | None, lang_code: str) -> Result:
        line = a.line()
        self.consent.clear()                         # no answer survives into another action
        if self.stop.is_set():
            return Result(STOPPED, line)
        gone = self._window_gone_refusal(a, line)
        if gone is not None:
            return gone
        if self.review is not None and a.verb not in ("read", "look", "done", "wait", "answer", "confirm"):
            if not self.review.allows(a, snap):
                return Result(FAILED, line, "the proposed action does not match the request or current screen")
            if self.stop.is_set():
                return Result(STOPPED, line)
        if not self.dry_run and snap is not None and snap.binding and not self._front_same(snap):
            return Result(STALE, line, "the window or tab changed since the screen was read")
        el = None
        if a.target is not None:
            el = snap.get(a.target) if snap is not None else None
            if el is None:
                return Result(FAILED, line, f"no element #{a.target} in the snapshot")
            if not el.enabled and a.verb in _ELEMENT_VERBS:
                return Result(FAILED, line, "element is disabled")
            if a.verb in ("type", "paste"):
                refused = self._refuse_text_control(el, line)
                if refused is not None:
                    return refused
            if a.verb in _ELEMENT_VERBS and not el.seen:
                if el.handle is None:
                    return Result(STALE, line, "the element changed since it was read")
                raw = self._control_attributes(el)
                if not reports_enabled(raw.get("AXEnabled")):
                    return Result(FAILED, line, "element is disabled")
                if not self._still_same(el, raw):
                    return Result(STALE, line, "the element changed since it was read")
        if a.verb in ("type", "paste") and el is None:
            el, refused = self._bare_text_target(a, line, snap)
            if refused is not None:
                return refused
        if a.verb in ("type", "paste"):
            refused = self._resolve_text(a, el, line)
            if refused is not None:
                return refused

        if a.verb == "confirm":
            return Result(NOOP, line, "model confirmation ignored")
        judged, pointed = snap, None
        if el is not None and el.kind == surface.SURFACE_KIND and a.start is None and a.verb in (*_ELEMENT_VERBS, "drag"):
            # Its middle is whatever happens to be drawn there: nothing in it is acted on without a point.
            return Result(FAILED, line, "a surface has no names in it: name a point of it (press #N x y, drag #N x1 y1 x2 y2)")
        if a.start is not None and el is not None and not self.dry_run and snap is not None:
            pointed = pointrules.judge(a, snap, el, self.reader, read=self.read_point, lang=lang_code, origin=self.point_origin)
            if pointed.failure:
                return Result(FAILED, line, pointed.failure)
            if self.confirmer == "direct":
                if any(not place.readable for place in pointed.found):
                    return Result(STALE, line, "the point could not be read")
                if not el.seen and pointed.risk and pointed.risk.ask == pointrules.UNSEEN:
                    return Result(STALE, line, "the surface could not be verified")
            judged = pointed.snapshot
        if pointed is None and a.target is None and a.verb in ("key", "type", "paste") and not self.dry_run:
            judged = self._with_the_focus(a, judged)
        refused = self._copy_refused(a, el, judged)
        if refused is not None:
            return refused
        is_paste_action = pasteguard.is_paste_action(a, el, judged)
        risk = pointed.risk if pointed is not None else classify(a, judged, el)
        if risk is None and is_erase(a) and judged:
            if not any(e.focused and e.handle is not None for e in judged.elements):
                risk = classify(a, None)
        if (risk is None and ((a.verb == "type" and el is None) or is_paste_action)
                and not self.dry_run and self._secure()):
            if self.confirmer == "direct":
                return Result(STALE, line, "unverified secure input", risk="credentials")
            risk = Risk("credentials", "")
        fingerprint, revision = None, None
        if risk is not None:
            if self.dry_run:
                return Result(DRY, line, risk=risk.kind)
            self.consent.clear()
            if is_paste_action and (revision := pasteguard.capture_revision()) is None:
                return Result(STALE, line, pasteguard.UNAVAILABLE, risk=risk.kind)
            fingerprint = pasteguard.fingerprint(a, judged, risk, revision)
            if not self._ask(risk, lang_code):
                self.consent.clear()
                return Result(REFUSED, line, "not confirmed", risk=risk.kind)
            self.consent.grant(fingerprint, risk.kind)
            if self.stop.is_set():
                self.consent.clear()
                return Result(STOPPED, line)
            if not self._front_same(snap):
                self.consent.clear()
                return Result(STALE, line, "the destination changed before dispatch")
            if not pasteguard.revision_is_current(revision):
                self.consent.clear()
                return Result(STALE, line, pasteguard.CHANGED, risk=risk.kind)
            # Bind dispatch to the effect and destination that were just checked.
            if not self.consent.consume(pasteguard.fingerprint(a, judged, risk, revision), risk.kind):
                self.consent.clear()
                return Result(STALE, line, "the action changed before dispatch", risk=risk.kind)
            if is_paste_action:
                self._ctx.paste_confirmation = pasteguard.PasteConfirmation(
                    revision, has_credentials_confirmation=risk.kind == "credentials")
        if self.stop.is_set():
            return Result(STOPPED, line)

        if a.verb in ("done", "wait"):
            return Result(NOOP, line)
        if a.verb in ("read", "look"):
            # The text or the picture of what is in front is taken by the runtime, not executed: it
            # answers in the next turn, so this line only ends the plan here.
            return Result(NOOP, line)
        if a.verb == "answer":
            return Result(NOOP, line, a.text or "")
        if a.verb == "draw":
            if self.overlay is None:
                return Result(NOOP, line, "no overlay")
            if el is None or not el.frame:
                return Result(NOOP, line, "the element has no place on the screen")
            self.overlay.draw(a.shape, el.frame, a.text or "", ms=_mark_ms("draw_ms"))
            return Result(DONE, line)
        if a.verb == "note":
            if self.overlay is None:
                return Result(NOOP, line, "no overlay")
            self.overlay.note(a.text or "", frame=el.frame if el is not None else None, ms=_mark_ms("note_ms"))
            return Result(DONE, line)
        if a.verb == "erase":
            if self.overlay is None:
                return Result(NOOP, line, "no overlay")
            self.overlay.erase()
            return Result(DONE, line)
        if self.dry_run:
            return Result(DRY, line, risk=risk.kind if risk else None)
        try:
            with self.takeover.acting() if self.takeover is not None else nullcontext():
                destination = judged if a.verb in ("key", "type", "paste") else snap
                changed = self._verify_dispatch(a, destination, risk)
                if changed is not None:
                    return changed

                reason = self._point_change_reason(a, snap, pointed, lang_code) if pointed is not None else None
                if reason is not None:
                    return Result(STALE, line, reason)
                if risk and pasteguard.fingerprint(a, judged, risk, revision) != fingerprint:
                    return Result(STALE, line, "the action changed before dispatch")
                if self.stop.is_set():
                    return Result(STOPPED, line)

                refused = pasteguard.dispatch_preflight(self, pasteguard.PasteRequest(a, el, destination, risk))
                return refused if refused is not None else getattr(self, "_do_" + a.verb)(a, el, destination, risk)
        except Exception as e:  # noqa: BLE001  one failing action must not kill the session
            return Result(FAILED, line, f"{type(e).__name__}: {e}")

    @staticmethod
    def _secure() -> bool:
        try:
            return bool(host.current().guards.secure_input_active())
        except Exception:  # noqa: BLE001  fail closed: an unreadable host or probe means secure
            return True

    def _copy_refused(self, a: Action, el: Element | None, snap: Snapshot | None) -> Result | None:
        """Refuse any copy that could take text from a secure or credential field."""
        return copydispatch.copy_refused(self, a, el, snap)

    def _copy_live_refused(self, el: Element | None, snap: Snapshot | None) -> bool:
        """Whether the live target or focused input is protected or cannot be read."""
        return copydispatch.live_refused(self, el, snap)

    def _copy_handle_refused(self, handle: object) -> bool:
        """Whether the live element is protected or its attributes cannot be read."""
        return copydispatch.handle_refused(self, handle)

    def _control_attributes(self, element: Element) -> dict[str, object]:
        return livecontrol.control_attributes(getattr(self.reader, "ax", None), element)

    def _refuse_text_control(self, el, line: str, is_focused: bool = False) -> Result | None:
        reason = controlaction.typing_refusal(el, is_focused=is_focused)
        if reason is not None:
            return Result(FAILED, line, reason)

        if self.dry_run or el.seen or el.handle is None:
            return None

        attributes = self._control_attributes(el)
        reason = controlaction.typing_refusal(el, attributes, is_focused=is_focused)
        if reason is None:
            return None

        return Result(FAILED, line, reason)

    def _live_attrs(self, handle: object, names: list[str] | None = None) -> dict[str, object]:
        return livecontrol.live_attrs(getattr(self.reader, "ax", None), handle, names)

    def _live_child_text(self, handle, depth: int = 0) -> str | None:
        """The child-derived label read live, for rows and buttons named by their content."""
        return livecontrol.live_child_text(getattr(self.reader, "ax", None), handle, depth)

    def _still_same(self, el, raw=None) -> bool:
        return livecontrol.still_same(getattr(self.reader, "ax", None), el, raw)

    def _point_change_reason(self, action: Action, snapshot: Snapshot, previous: pointrules.Judged, lang: str) -> str | None:
        """Why the point may no longer be acted on, or None when what is there is unchanged."""
        current = pointrules.judge(action, snapshot, snapshot.get(action.target), self.reader,
                                   read=self.read_point, lang=lang, origin=self.point_origin)
        if current.failure:
            return current.failure
        if current.found == previous.found and current.risk == previous.risk:
            return None

        return "what is at the point changed before dispatch"

    def _drawn_label(self, snapshot: Snapshot, target: Element) -> str:
        pid = (snapshot.app or {}).get("pid")

        return seencheck.fresh_words(self.reader, pid, target, self.read_point)

    def _seen_dispatch_changed(self, action: Action, snapshot: Snapshot | None, line: str) -> Result | None:
        """Re-read every seen endpoint right before dispatch: unchanged or stale, never guessed."""
        targets = seencheck.seen_targets(action, snapshot)
        if not targets:
            return None

        if self.stop.is_set():
            return Result(STOPPED, line)
        if not self._front_same(snapshot):
            return Result(STALE, line, "the destination changed before dispatch")

        pid = (snapshot.app or {}).get("pid") if snapshot is not None else None
        reason = seencheck.verify_targets(targets, self.reader, pid, self.read_point)

        if self.stop.is_set():
            return Result(STOPPED, line)
        if not self._front_same(snapshot):
            return Result(STALE, line, "the destination changed before dispatch")
        if reason is not None:
            return Result(STALE, line, reason)

        return None

    def _verify_dispatch(self, action: Action, snapshot: Snapshot | None, risk: Risk | None) -> Result | None:
        line = action.line()
        if self.stop.is_set():
            return Result(STOPPED, line)
        if not self._front_same(snapshot):
            return Result(STALE, line, "the destination changed before dispatch")

        if action.target is None and action.verb in ("key", "type", "paste", "select", "copy", "select_text",
                                                     "back", "forward", "tab"):
            moves_focus = action.verb == "key" and controlaction.key_only_dismisses_or_moves(action.text or "")
            changed = self._verify_active_focus(snapshot, line, check_focus=not moves_focus)
            if changed is not None:
                return changed
        if action.verb in _ELEMENT_VERBS and snapshot is not None:
            changed = self._verify_endpoints(action, snapshot, risk)
            if changed is not None:
                return changed

        destructive = risk is not None and risk.kind == "delete" and is_erase(action)
        if risk is not None and not self._same_selection(snapshot, destructive):
            return Result(STALE, line, "the selection could not be verified before dispatch")

        return None

    def _verify_endpoints(self, action: Action, snapshot: Snapshot, risk: Risk | None) -> Result | None:
        line = action.line()
        for number in (action.target, action.target2):
            if number is None:
                continue
            target = snapshot.get(number)
            if target is None or not target.enabled:
                return Result(FAILED, line, f"destination #{number} is missing or disabled")
            verify_drawing = target.seen and risk is not None and action.start is None
            if verify_drawing and (not target.label or self._drawn_label(snapshot, target) != target.label):
                return Result(STALE, line, "the drawn target could not be verified")

            changed = self._verify_target(target, snapshot, line)
            if changed is not None:
                return changed

        return None

    def _same_selection(self, original: Snapshot | None, destructive_key: bool = False) -> bool:
        from . import axtree
        from .safety import deletion_state_matches

        if original is None:
            return not destructive_key
        has_rows = any(element.kind in ("row", "cell") for element in original.elements)
        if not destructive_key and not original.binding and not has_rows:
            return True
        if not self._front_same(original):
            return False

        try:
            current = axtree.capture(self.reader, menus=False)
        except (AttributeError, RuntimeError, OSError, TypeError, ValueError):
            return False

        if not self._front_same(original):
            return False
        edit = getattr(self._ctx, "drawing_edit", None)
        if edit is not None:
            return current.window == original.window and canvasedit.current(self.reader, current) == edit
        if destructive_key:
            return deletion_state_matches(original, current)

        return (
            current.binding == original.binding and original.app.get("pid") == current.app.get("pid")
            and original.app.get("bundle_id") == current.app.get("bundle_id")
            and original.scope == current.scope and original.window == current.window
            and original.dialog == current.dialog and selection_matches(original, current)
            and (not original.binding or focus_matches(original, current))
        )

    def _front_same(self, snap: Snapshot | None) -> bool:
        if snap is None:
            return True
        if not snap.app:
            return snap.binding is None
        front = getattr(self.reader, "front", None)
        if not callable(front):
            return snap.binding is None
        try:
            cur = front()
        except Exception:
            return False
        if not isinstance(cur, dict) or not cur:
            return False
        spid, fpid = snap.app.get("pid"), cur.get("pid")
        if snap.binding is not None:
            if not spid or fpid != spid or not snap.binding.matches(self.reader.ax, spid):
                return False
        if spid and (not fpid or str(spid) != str(fpid)):
            return False
        sb, fb = snap.app.get("bundle_id"), cur.get("bundle_id")
        if sb and sb != fb:
            return False
        sp, fp = snap.app.get("path"), cur.get("path")
        if sp and sp != fp:
            return False
        for key in ("window", "title"):
            sw, fw = getattr(snap, "window", "") if key == "window" else snap.app.get("title"), cur.get(key)
            if sw and fw and sw != fw:
                return False
        return True

    def _verify_target(self, el, snap, line: str, require_focus: bool = False) -> Result | None:
        """Recheck identity, front app, enabled state, focus and secure status before input."""
        if self.stop.is_set():
            return Result(STOPPED, line)
        if not self._front_same(snap):
            return Result(STALE, line, "the front app changed since the screen was read")
        if el is None or getattr(el, "seen", False):
            return None
        raw = self._control_attributes(el) if el.handle is not None else {}
        if not self._still_same(el, raw):
            return Result(STALE, line, "the element changed during the action")
        if not reports_enabled(raw.get("AXEnabled")):
            return Result(FAILED, line, "element is disabled")
        if require_focus and (snap.binding or "AXFocused" in raw):
            if not self._still_focused(el, self._live_focused_handle(snap), raw):
                return Result(STALE, line, "the target lost keyboard focus")
        sub = str(raw.get("AXSubrole") or "")
        secure_roles = set(safety_rules().get("secure_subroles") or [])
        if sub and sub in secure_roles and not el.secure:
            return Result(STALE, line, "the target became a secure field")
        if el.secure and (el.subrole in secure_roles or sub) and sub not in secure_roles:
            return Result(STALE, line, "the target is no longer a secure field")
        return None

    def _verify_active_focus(self, snap: Snapshot | None, line: str, check_focus: bool = True) -> Result | None:
        """Check a targetless action's focused control, unless a key only dismisses or moves."""
        if self.stop.is_set():
            return Result(STOPPED, line)
        if snap is None:
            return None
        if not self._front_same(snap) or command_target.key_window_changed(self.reader, snap):
            return Result(STALE, line, "the front app or window changed since the screen was read")
        if not check_focus:
            return None
        live = self._live_focused_handle(snap)
        el = next((element for element in snap.elements if element.focused), None)
        if el is None or el.seen or el.handle is None:
            return None
        raw = self._control_attributes(el)
        if not self._still_same(el, raw):
            return Result(STALE, line, "the focused element changed")
        if not self._still_focused(el, live, raw):
            return Result(STALE, line, "the focused element lost keyboard focus")
        if not reports_enabled(raw.get("AXEnabled")):
            return Result(FAILED, line, "the focused element is disabled")
        sub = str(raw.get("AXSubrole") or "")
        secure_roles = set(safety_rules().get("secure_subroles") or [])
        if sub and sub in secure_roles and not el.secure:
            return Result(STALE, line, "the focused element became secure")
        if el.secure and el.subrole in secure_roles and sub not in secure_roles:
            return Result(STALE, line, "the focused element is no longer secure")
        return None

    def _still_focused(self, el, live: object | None, raw: dict) -> bool:
        """Whether the keyboard is in this control: the app's own focused element when it can be read,
        the control itself or one of the elements inside it, else the control's own AXFocused flag.
        A control whose focus is neither read nor affirmed is treated as no longer focused."""
        if live is not None:
            return live == el.handle or el.handle in self._ancestors(live, FOCUS_ANCESTORS)

        return reports_focused(raw.get("AXFocused"))

    def _hit_verifies(self, el, x: float, y: float, snap: Snapshot | None) -> bool:
        """A hit-test agrees with the snapshot element at (x, y), for an explicit unsupported AX action."""
        if snap is None or not snap.app.get("pid"):
            return False
        try:
            hit = pointwords.element_at(self.reader, int(snap.app["pid"]), x, y)
        except Exception:  # noqa: BLE001  a hit test that fails verifies nothing
            return False
        if hit is None:
            return False
        return el.handle is not None and hit == el.handle

    def _do_open_app(self, a, el, snap, risk) -> Result:
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        found = apps.resolve(a.text)
        if found is None:
            return Result(FAILED, a.line(), f"no installed app matches {a.text!r}")
        path, how = found
        background = self._opens_in_background()
        pinned = command_target.current()
        if background and pinned is not None and liveapps.same_app_path(pinned.path, path) and pinned.is_alive(self.reader):
            # The app this command works in, already open with its window, behind the user's:
            # there is nothing to open, and asking the system again can bring it forward.
            self.last_opened = path
            return Result(DONE, a.line(), f"{path.rsplit('/', 1)[-1][:-4]} (already open)")
        argv = ["/usr/bin/open", "-g", "-a", path] if background else ["/usr/bin/open", "-a", path]
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return Result(FAILED, a.line(), (r.stderr or "").strip())
        name = path.rsplit("/", 1)[-1][:-4]
        if apps.is_browser(path):
            self.browser = path
        self.last_opened = path
        if not getattr(self._ctx, "wait", True):
            return Result(DONE, a.line(), f"{name} ({how})")   # the main thread waits and moves the target
        if background:
            moved = command_target.move_within(self.reader, path, self.stop.is_set)
            if moved is None:
                return Result(STOPPED if self.stop.is_set() else FAILED, a.line(), f"{name} did not appear")
            return Result(DONE, a.line(), f"{name} ({how})")
        if self.wait_front(path, FRONT_WAIT_S):
            self.reader.pump(0.25)
            return Result(DONE, a.line(), f"{name} ({how})")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        return Result(FAILED, a.line(), f"{name} did not come to the front")   # timeout, not cancellation

    def _bring_front(self, path: str) -> None:
        """Ask again for an app to come to the front: macOS lets the app that is active decide
        whether a launch may take the screen from it, and an accessibility client may set it."""
        record = command_target.running_app(self.reader, path)
        if not record or not record.get("pid"):
            return
        try:
            from AppKit import NSRunningApplication
            app = NSRunningApplication.runningApplicationWithProcessIdentifier_(int(record["pid"]))
            if app is None:
                return
            app.activateWithOptions_(1 << 0)        # all of its windows
            self.reader.ax.set_attr(self.reader.ax.app_element(int(record["pid"])), "AXFrontmost", True)
        except Exception:  # noqa: BLE001  asking again is a courtesy: the wait decides
            pass

    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        """Block (main thread) until the app at `path` is the front app, by bundle path, and make it
        the command's target. An app already in front returns at once."""
        pinned = command_target.current()
        if pinned is not None and liveapps.same_app_path(pinned.path, path):
            # Deliberately opened behind: what is waited for is its window, not the keyboard.
            return pinned.is_alive(self.reader)
        start = time.monotonic()
        nudges = [0.7, 2.5, 5.0]                           # when to ask again, if it is still behind
        while not self._front_app(path) and time.monotonic() - start < timeout and not self.stop.is_set():
            if nudges and time.monotonic() - start >= nudges[0]:
                nudges.pop(0)
                self._bring_front(path)
            self.reader.pump(0.04)
        return self._front_app(path)

    def _front_app(self, path: str) -> bool:
        """Whether the app at `path` is in front now, which makes it the command's target."""
        front = command_target.actual_front(self.reader)
        if not front or not liveapps.same_app_path(str(front.get("path") or ""), path):
            return False
        command_target.move(self.reader, path)
        return True

    def _do_open_url(self, a, el, snap, risk) -> Result:
        """Go to a page in the browser, in the tab already open or in a new one for the `tab` form."""
        url = (a.text or "").strip()
        if not url.lower().startswith(("https://", "http://")):
            return Result(FAILED, a.line(), "only http(s) URLs are opened")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        from .fast import default_browser
        browser = self.browser or default_browser()
        background = self._opens_in_background()
        if browser:
            self.browser = browser
            if browser == self.last_opened:                      # this command just launched it
                self._wait_launched(browser)
                if self.stop.is_set():
                    return Result(STOPPED, a.line())
            load_behind = background and not a.opens_in_new_tab
            if load_behind and self._target_is_browser(browser) and self._window_navigation_supported():
                return self._open_in_background(a, browser, url)
            if not background:
                how = self._navigate(browser, url, a.opens_in_new_tab)
                if how:
                    self.last_opened = browser
                    command_target.move(self.reader, browser)
                    if a.opens_in_new_tab and not chain.is_same_site(how, url):
                        return Result(FAILED, a.line(), f"the front tab shows {how}")

                    return Result(DONE, a.line(), "new tab, in front" if a.opens_in_new_tab else how,
                                  new_tab=a.opens_in_new_tab)
        if background:
            return self._open_page_without_the_front(a, browser, url)
        argv = ["/usr/bin/open", "-a", browser, url] if browser else ["/usr/bin/open", url]
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        self.last_opened = browser or self.last_opened
        target_app = browser or str((command_target.actual_front(self.reader) or {}).get("path") or "")
        if target_app:
            command_target.move(self.reader, target_app)
        detail, claim = plain_open_detail(a.opens_in_new_tab, (r.stderr or ""))
        return Result(DONE if r.returncode == 0 else FAILED, a.line(), detail, fallback=claim)

    def _target_is_browser(self, browser_path: str) -> bool:
        """Whether the pinned target is the browser the page is asked for."""
        pinned = command_target.current()
        return pinned is not None and liveapps.same_app_path(pinned.path, browser_path)

    def _window_navigation_supported(self) -> bool:
        """Whether the pinned browser is observed to load a page in its own window in the background."""
        pinned = command_target.current()
        if pinned is None:
            return False

        operation = capabilities.BackgroundOperation.NAVIGATE_WINDOW
        return capabilities.can_work_in_background(pinned.bundle_id, operation)

    def _open_page_without_the_front(self, action: Action, browser: str, url: str) -> Result:
        """Open a page in a new tab without taking the screen from the app the user is in."""
        argv = ["/usr/bin/open", "-g", "-a", browser, url] if browser else ["/usr/bin/open", "-g", url]
        if self.stop.is_set():
            return Result(STOPPED, action.line())

        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        self.last_opened = browser or self.last_opened
        if r.returncode == 0 and browser:
            command_target.move(self.reader, browser)
        detail = (r.stderr or "").strip() or "opened without the front"

        return Result(DONE if r.returncode == 0 else FAILED, action.line(), detail)

    def _navigate(self, browser_path: str, url: str, in_new_tab: bool = False) -> str | None:
        """Ask the browser for `url`: the tab in front, or a new tab whose address it reads back."""
        kind = _browser_scripting_kind(browser_path)
        if kind is None:
            return None

        ask = navigate_new_tab if in_new_tab else navigate_current_tab
        return ask(browser_path, url, kind)

    def _open_in_background(self, action: Action, browser: str, url: str) -> Result:
        pinned = command_target.current()
        failure = Result(FAILED, action.line(), "the page could not be opened in its window")
        if pinned is None or not liveapps.same_app_path(pinned.path, browser):
            return failure

        taken = handback.remember(self.reader, pinned.pid, self._background_pointer)
        if taken is None or self.stop.is_set():
            return failure

        navigation = self._navigate_in_window(pinned, url) if pinned.is_alive(self.reader) else None
        if navigation and not self.stop.is_set() and pinned.is_alive(self.reader):
            self.last_opened = browser
            self._wait_for_background_load(pinned)

        if handback.browser_came_forward(self.reader, taken, self.stop.is_set):
            self._ctx.handback, self._ctx.brought_forward = taken, True

        if command_target.window_closed():
            return Result(FAILED, action.line(), command_target.WINDOW_CLOSED)
        if not command_target.is_current(pinned):
            return failure
        if not pinned.is_alive(self.reader):
            command_target.mark_closed()
            return Result(FAILED, action.line(), command_target.WINDOW_CLOSED)
        if self.stop.is_set():
            return Result(STOPPED, action.line())

        return Result(DONE, action.line(), navigation) if navigation else failure

    def _wait_for_background_load(self, pinned: command_target.Target) -> None:
        """Wait through Chromium redirects, but give the front back as soon as it is taken."""
        if self._scripting_kind(pinned.path) != "chromium":
            return

        deadline = time.monotonic() + LOAD_WAIT_S
        while time.monotonic() < deadline and not self.stop.is_set():
            self.reader.pump(0.15)
            if self.stop.is_set() or not command_target.is_current(pinned) or not pinned.is_alive(self.reader):
                break
            if handback.target_in_front(self.reader, pinned.pid):
                break
            if not self._chromium_loading(pinned):
                break

    def _chromium_loading(self, pinned: command_target.Target) -> bool:
        """Whether the pinned Chromium window's tab is still loading."""
        return is_chromium_loading(pinned.path)

    def _scripting_kind(self, browser_path: str) -> str | None:
        """How this browser is scripted (data/fast.yaml: browser_scripting), or None."""
        return _browser_scripting_kind(browser_path)

    def _navigate_in_window(self, pinned: command_target.Target, url: str) -> str | None:
        """Load `url` in the tab of the pinned browser window, without bringing it forward.

        A browser's scripting names its windows with numbers of its own, not the system's: the
        pinned window is found by its place on the screen, and by its title when two of the
        browser's windows are in the same place. When that does not name one window, nothing is
        loaded: another window could be the person's."""
        kind = self._scripting_kind(pinned.path)
        window = targetwindow.pinned_window(self.reader, pinned.pid)
        number = targetwindow.window_number(self.reader, window) if window is not None else None
        frame = vision.window_numbered(number) if number is not None else None
        if not frame and window is not None:
            frame = liveapps.frame_of(self.reader, window)   # most apps give their windows no number
        if kind is None or not frame:
            return None
        try:
            title = str(self.reader.ax.attr_raw(window, "AXTitle") or "")
        except Exception:  # noqa: BLE001
            title = ""
        script = window_script(pinned.path.rsplit("/", 1)[-1][:-4], kind, frame, title, url)
        if not command_target.is_current(pinned) or not pinned.is_alive(self.reader):
            return None
        if self.stop.is_set() or not command_target.is_in_background():
            return None

        return "same tab" if run_window_script(script) else None

    def _wait_launched(self, app_path: str, timeout: float = 6.0) -> None:
        """A URL sent to a browser that is still starting can land behind its first, empty window:
        wait until the app has finished launching (returns at once when it was already running)."""
        try:
            from AppKit import NSRunningApplication
            from Foundation import NSBundle
            bid = NSBundle.bundleWithPath_(app_path).bundleIdentifier()
        except Exception:
            return
        deadline = time.monotonic() + timeout
        waited = False
        while time.monotonic() < deadline and not self.stop.is_set():
            running = NSRunningApplication.runningApplicationsWithBundleIdentifier_(bid)
            if len(running) and all(r.isFinishedLaunching() for r in running):
                break
            waited = True
            time.sleep(0.05)
        if waited:
            time.sleep(0.4)

    def _do_open_path(self, a, el, snap, risk) -> Result:
        """Show a folder in the file browser. Folders only: opening a file could run it."""
        import os
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        path = os.path.realpath(os.path.expanduser((a.text or "").strip()))
        home = os.path.realpath(os.path.expanduser("~"))
        if not os.path.isdir(path) or path.endswith(".app"):
            return Result(FAILED, a.line(), "not a folder")
        if not (path == home or path.startswith(home + os.sep) or path == "/Applications"):
            return Result(FAILED, a.line(), "only folders in the home folder, or /Applications")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        background = self._opens_in_background()
        argv = ["/usr/bin/open", "-g", path] if background else ["/usr/bin/open", path]
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return Result(FAILED, a.line(), (r.stderr or "").strip())
        folder_app = apps.resolve("Finder")
        if folder_app is not None:
            self.last_opened = folder_app[0]
            command_target.move(self.reader, folder_app[0])
        return Result(DONE, a.line())

    def _do_save(self, a, el, snap, risk) -> Result:
        return savepanel.save(self, a, self._ctx.lang)

    def _window_frame(self, snap) -> list | None:
        """[x, y, w, h] of the front window of the snapshot's app, or None when it cannot be known."""
        try:
            found = vision.window_of(int((snap.app or {}).get("pid") or 0)) if snap is not None else None
            return found[1] if found else None
        except Exception:  # noqa: BLE001
            return None

    def _out_of_view(self, el, snap) -> bool:
        """Scrolled out of view: the reader said so, or (for a page, whose tree lists what is below
        the fold with the rest) its centre is outside the window."""
        if getattr(el, "offscreen", False):
            return True
        f = el.frame
        if not el.in_web or not f or f[2] <= 0 or f[3] <= 0:
            return False
        win = self._window_frame(snap)
        if win is None:
            return False
        cx, cy = f[0] + f[2] / 2, f[1] + f[3] / 2
        return not (win[0] <= cx <= win[0] + win[2] and win[1] <= cy <= win[1] + win[3])

    def _reveal(self, el, snap=None) -> None:
        """An element that is scrolled out of view is brought into view first, and its place on
        the screen read again: the user has to see what is touched, and the pointer has to go
        where it now is."""
        if el.handle is None or not self._out_of_view(el, snap):
            return
        if self.scroller is None:
            self.scroller = Scroller()
        if not self.scroller.reveal(self.reader.ax, el.handle, should_stop=self.stop.is_set):
            if self.stop.is_set():
                return
            el.frame = None                               # not shown: press it through accessibility, without pointing
            return
        time.sleep(0.15)                                  # the scroll animates
        frame = T.frame_of(self.reader.ax.attrs(el.handle, ["AXFrame", "AXPosition", "AXSize"]) or {})
        el.frame = [round(x, 1) for x in frame] if frame else None
        el.offscreen = False

    def _point_at(self, el, snap=None) -> bool:
        """Glide the pointer to the element, so the user sees what is about to be touched.

        False when cancellation won before or during the glide: the caller must not act.
        """
        self._reveal(el, snap)
        if self.stop.is_set():
            return False
        from . import privacy
        if not privacy.targets_shown():
            return True
        if command_target.is_target_behind(self.reader):
            # The glide and the ring are drawn over another app when the target is not in front.
            return True
        from .fast import config
        cfg = config().get("pointer") or {}
        if not cfg.get("animate", True) or environment.variable("POINTER") == "0":
            if self.overlay is not None and el.frame:
                self.overlay.ring(list(el.frame), el.label[:40])
            return not self.stop.is_set()
        f = el.frame
        if f and f[2] > 0 and f[3] > 0:
            if self.overlay is not None:
                self.overlay.ring(list(f), el.label[:40])
            done = self._pointer_input().glide_to(f[0] + f[2] / 2, f[1] + f[3] / 2, int(cfg.get("ms", 180)),
                                                  should_stop=self.stop.is_set)
            return bool(done) and not self.stop.is_set()
        return not self.stop.is_set()

    def _do_copy_page(self, a, el, snap, risk) -> Result:
        """The whole text of the page or document in front, onto the clipboard: read on this Mac
        and never sent anywhere, so it is exact, quick and private."""
        from . import page_text_format, pagetext
        got = pagetext.read(self.reader, max_chars=60000)
        text = page_text_format.format_page_text(got.get("text") or "")
        if not text:
            return Result(FAILED, a.line(), "nothing could be read here")

        refused = self._copy_refused(a, None, snap)
        if refused is not None:
            return refused
        if not clipboard.set(text):
            return Result(FAILED, a.line(), "could not write to the clipboard")
        return Result(DONE, a.line(), f"{len(text)} characters of the page")

    def _do_point(self, a, el, snap, risk) -> Result:
        """A click on a point inside an element: once for press, twice for open, secondary for menu."""
        x, y = surface.point_inside(self.point_origin or el.frame, a.start)
        allowed = self._pointer_allowed(a.line())
        if allowed is not None:
            return allowed
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if not self._front_same(snap):
            return Result(STALE, a.line(), "the window or tab changed before the click")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        # No glide and no pause after: the click takes the pointer there and what follows reads the screen.
        clicked = self._click(x, y, count=2 if a.verb == "open" else 1, button="right" if a.verb == "menu" else "left", settle_s=0.0)
        if not clicked:
            return Result(STOPPED, a.line())
        return Result(DONE, a.line(), "clicked on the point", fallback="pixel", risk=risk.kind if risk else None)

    def _do_open(self, a, el, snap, risk) -> Result:
        """Double click a row or cell; open anything else with a press."""
        if a.start is not None:
            return self._do_point(a, el, snap, risk)
        if el.seen and not seencheck.has_usable_frame(el):
            return Result(STALE, a.line(), seencheck.STALE_SEEN)
        if (copydispatch.is_explicit_copy(a, el, snap) or el.kind not in ("row", "cell")
                or el.in_web or not (el.frame and el.frame[2] > 0 and el.frame[3] > 0)):
            return self._do_press(a, el, snap, risk)
        if not self._point_at(el, snap) or self.stop.is_set():
            return Result(STOPPED, a.line())
        allowed = self._pointer_allowed(a.line())
        if allowed is not None:
            return allowed
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        changed = self._verify_target(el, snap, a.line()) or pasteguard.dispatch_refused(self, a, risk, el, snap)
        if changed is not None:
            return changed
        if risk is not None and not self._same_selection(snap):
            return Result(STALE, a.line(), "the selection changed before the open")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        changed = self._seen_dispatch_changed(a, snap, a.line())
        if changed is not None:
            return changed
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if not self._click(*self._grip(el), count=2):
            return Result(STOPPED, a.line())
        return Result(DONE, a.line(), "opened", risk=risk.kind if risk else None)

    def _do_press(self, a, el, snap, risk) -> Result:
        if a.start is not None:
            return self._do_point(a, el, snap, risk)
        if el.seen and not seencheck.has_usable_frame(el):
            return Result(STALE, a.line(), seencheck.STALE_SEEN)
        is_paste_action = pasteguard.is_paste_action(a, el, snap)
        is_copy_action = copydispatch.is_explicit_copy(a, el, snap)
        request = press_request(self.reader, el) if not (is_paste_action or is_copy_action) else None
        if (delivered := self._deliver_in_target(a.line(), request)) is not None:
            return delivered
        if not self._point_at(el, snap):                # stopped before or while the pointer was on its way
            return Result(STOPPED, a.line())
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        refused = self._copy_refused(a, el, snap)
        if refused is not None:
            return refused
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        changed = self._verify_target(el, snap, a.line()) or pasteguard.dispatch_refused(self, a, risk, el, snap)
        if changed is not None:
            return changed
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if risk is not None and not self._same_selection(snap):
            return Result(STALE, a.line(), "the selection changed before the press")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if not el.seen and el.role in ("AXRow", "AXCell") and not el.in_web and not is_copy_action:
            # A row of a native list: pressing it selects it (in Finder, AXPress would open the
            # file). Opening is `open #N`.
            if self._select_row(el):
                return Result(DONE, a.line(), "selected", risk=risk.kind if risk else None)
        if el.seen:
            if is_paste_action:
                return Result(FAILED, a.line(), "the paste control read from the pixels has no accessibility handle")
            if is_copy_action:
                return Result(FAILED, a.line(), copydispatch.SEEN_COPY_REFUSAL)
            if self.stop.is_set():
                return Result(STOPPED, a.line())
            allowed = self._pointer_allowed(a.line())
            if allowed is not None:
                return allowed
            changed = self._seen_dispatch_changed(a, snap, a.line())
            if changed is not None:
                return changed
            if self.stop.is_set():
                return Result(STOPPED, a.line())
            if not self._click(el.frame[0] + el.frame[2] / 2, el.frame[1] + el.frame[3] / 2):
                return Result(STOPPED, a.line())
            return Result(DONE, a.line(), "seen on the screen", fallback="pixel", risk=risk.kind if risk else None)
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        refused = self._copy_refused(a, el, snap)
        if refused is not None:
            return refused
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        AS = self.reader.ax.AS
        err = AS.AXUIElementPerformAction(el.handle, "AXPress")
        err = err[0] if isinstance(err, tuple) else err
        if err == 0:
            if el.role in CHOICE_ROLES:
                opened = self._read_open_menu(a, self._ancestors(el.handle), snap, risk, None)
                if opened.status == STOPPED:
                    return opened
            return Result(DONE, a.line(), risk=risk.kind if risk else None)
        if err == AX_CANNOT_COMPLETE:
            # The app did not answer in time, which is what a press that opens a sheet or starts a
            # navigation looks like. Pressing again, or clicking, could do it twice.
            return Result(DONE, a.line(), "sent; the app did not answer in time", risk=risk.kind if risk else None)
        if err == AX_INVALID_ELEMENT:
            return Result(STALE, a.line(), "the element is gone")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if (err == AX_ACTION_UNSUPPORTED and el.role in ("AXRow", "AXCell")
                and not is_paste_action and not is_copy_action):
            if self.reader.ax.set_attr(el.handle, "AXSelected", True) == 0:
                return Result(DONE, a.line(), "selected")
        if (err == AX_ACTION_UNSUPPORTED and not is_paste_action and not is_copy_action
                and el.frame and el.frame[2] > 0 and el.frame[3] > 0):
            x, y = el.frame[0] + el.frame[2] / 2, el.frame[1] + el.frame[3] / 2
            allowed = self._pointer_allowed(a.line())
            if allowed is not None:
                return allowed
            changed = self._verify_target(el, snap, a.line())
            if changed is not None:
                return changed
            if self._hit_verifies(el, x, y, snap):
                if self.stop.is_set():
                    return Result(STOPPED, a.line())
                if self._click_verified(x, y) is False or self.stop.is_set():
                    return Result(STOPPED, a.line())
                return Result(DONE, a.line(), "unsupported AX action; verified at its place", fallback="pixel")
        return Result(FAILED, a.line(), f"AXPress failed ({err}); the element was not touched at a guess")

    def _click(self, x: float, y: float, count: int = 1, button: str = "left",
               settle_s: float = DEFAULT_CLICK_SETTLE_SECONDS) -> bool:
        if self.stop.is_set() or command_target.is_target_behind(self.reader):
            return False

        clicked = self._pointer_input().click(
            x, y, count=count, should_stop=self.stop.is_set, button=button, settle_s=settle_s)
        return clicked is not False and not self.stop.is_set()

    def _click_verified(self, x: float, y: float) -> bool:
        return self._click(x, y)

    def _focus(self, a, el, snap, risk, check_secure: bool = True) -> tuple[str | None, Result | None]:
        """Put keyboard focus on `el` like `type` does; returns the fallback and a result when not focused."""
        fallback = None
        if el.seen and not seencheck.has_usable_frame(el):
            return fallback, Result(STALE, a.line(), seencheck.STALE_SEEN)
        if not self._point_at(el, snap):
            return fallback, Result(STOPPED, a.line(), "stopped while moving to the target")
        changed = pasteguard.keyboard_refused(el, snap, a.line()) or self._verify_target(el, snap, a.line())
        if changed is not None:
            return fallback, changed
        if a.verb in ("type", "paste"):
            refused = self._refuse_text_control(el, a.line())
            if refused is not None:
                return fallback, refused
        if self.stop.is_set():
            return fallback, Result(STOPPED, a.line())
        ok = el.handle is not None and self.reader.ax.set_attr(el.handle, "AXFocused", True) == 0
        if not ok and el.frame and el.frame[2] > 0:
            if self.stop.is_set():
                return fallback, Result(STOPPED, a.line())
            allowed = self._pointer_allowed(a.line())
            if allowed is not None:
                return fallback, allowed
            if self.stop.is_set():
                return fallback, Result(STOPPED, a.line())
            changed = self._seen_dispatch_changed(a, snap, a.line())
            if changed is not None:
                return fallback, changed
            if self.stop.is_set():
                return fallback, Result(STOPPED, a.line())
            if not self._click(el.frame[0] + el.frame[2] / 2, el.frame[1] + el.frame[3] / 2):
                return fallback, Result(STOPPED, a.line())
            fallback = "pixel"
        elif not ok:
            changed = self._seen_dispatch_changed(a, snap, a.line())
            if changed is not None:
                return fallback, changed
            if self.stop.is_set():
                return fallback, Result(STOPPED, a.line())
            return fallback, Result(FAILED, a.line(), "could not focus the element")
        time.sleep(0.08)
        if self.stop.is_set():
            return fallback, Result(STOPPED, a.line())
        changed = self._verify_target(el, snap, a.line(), require_focus=True)
        if changed is not None:
            return fallback, changed
        if a.verb in ("type", "paste"):
            refused = self._refuse_text_control(el, a.line())
            if refused is not None:
                return fallback, refused
        # Only now is it known where the keys will go. A password field that the snapshot did
        # not mark as one is caught here, by asking the system.
        if check_secure and (risk is None or risk.kind != "credentials") and self._secure():
            lang = getattr(self._ctx, "lang", L.available()[0])
            if self.confirmer == "direct":
                return fallback, Result(STALE, a.line(), "secure input changed", risk="credentials")
            effective = Risk("credentials", el.label or el.kind)
            self.consent.clear()
            is_paste_action = pasteguard.is_paste_action(a)
            revision = pasteguard.capture_revision() if is_paste_action else None
            if is_paste_action and revision is None:
                return fallback, Result(STALE, a.line(), pasteguard.UNAVAILABLE, risk="credentials")
            fingerprint = pasteguard.fingerprint(a, snap, effective, revision)
            if not self._ask(effective, lang):
                self.consent.clear()
                return fallback, Result(REFUSED, a.line(), "not confirmed", risk="credentials")
            self.consent.grant(fingerprint, effective.kind)
            if self.stop.is_set():
                self.consent.clear()
                return fallback, Result(STOPPED, a.line())
            if not pasteguard.revision_is_current(revision):
                self.consent.clear()
                return fallback, Result(STALE, a.line(), pasteguard.CHANGED, risk="credentials")
            changed = self._verify_target(el, snap, a.line(), require_focus=True)
            if changed is not None:
                self.consent.clear()
                return fallback, changed
            if not self.consent.consume(pasteguard.fingerprint(a, snap, effective, revision), effective.kind):
                self.consent.clear()
                return fallback, Result(STALE, a.line(), "the action changed before dispatch")
            if is_paste_action:
                self._ctx.paste_confirmation = pasteguard.PasteConfirmation(revision, has_credentials_confirmation=True)
        return fallback, None

    def _do_type(self, a, el, snap, risk) -> Result:
        fallback = None
        if el is not None:
            fallback, refused = self._focus(a, el, snap, risk)
            if refused is not None:
                return refused
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        allowed = self._hardware_input_allowed(a.line())
        if allowed is not None:
            return allowed
        typed = getattr(self._ctx, "text", None)
        text = self._localised((a.text or "") if typed is None else typed)
        if (delivered := self._deliver_in_target(a.line(), typing_request(self.reader, el, text))) is not None:
            return delivered
        edited = self._replace_live_field(a, el, snap, text)
        if edited is not None:
            return edited
        if a.target is not None and el is not None and not self.dry_run and controlaction.holds_replaceable_value(el):
            # A named one-line field that already holds something: what is typed takes its place.
            self._press("cmd+a")
            time.sleep(0.03)
        if el is None and self._secure() and (risk is None or risk.kind != "credentials"):
            if self.confirmer == "direct":
                return Result(STALE, a.line(), "secure input changed", risk="credentials")
            lang = getattr(self._ctx, "lang", L.available()[0])
            effective = Risk("credentials", "")
            self.consent.clear()
            fingerprint = action_fingerprint(a, snap, effective)
            if not self._ask(effective, lang):
                self.consent.clear()
                return Result(REFUSED, a.line(), "not confirmed", risk="credentials")
            self.consent.grant(fingerprint, effective.kind)
            if self.stop.is_set() or not self.consent.consume(action_fingerprint(a, snap, effective), effective.kind):
                self.consent.clear()
                return Result(STOPPED if self.stop.is_set() else STALE, a.line())
        changed = self._verify_input(el, snap, a.line())
        if changed is not None:
            return changed
        if self._type_text(text) is False:
            return Result(STOPPED, a.line(), "stopped while typing")

        return Result(DONE, a.line(), self._typed_field_detail(a, el, risk), fallback=fallback,
                      risk=risk.kind if risk else None)

    @staticmethod
    def _localised(text: str) -> str:
        """A number typed into an app is written with the system's decimal mark, whatever
        language it was said in (runtime/mathrule.py marks the place)."""
        from .mathrule import DECIMAL
        if DECIMAL not in text:
            return text
        return text.replace(DECIMAL, keys.decimal_separator())

    def _typing_chunk(self) -> int:
        """How many characters go in one key event. A text field takes sixteen at a time, which is
        what makes a long text quick. Anything else reads keys one by one (a calculator, a list
        that selects as one types, a game): given "1234+5678=" in one piece it took the "1"."""
        if self.dry_run:
            return 16
        try:
            ax = self.reader.ax
            front = self.reader.front() or {}
            el = ax.attr_raw(ax.app_element(front["pid"]), "AXFocusedUIElement")
            role = ax.attr(el, "AXRole") if el is not None else None
        except Exception:  # noqa: BLE001
            return 1
        return 16 if role in ("AXTextField", "AXTextArea", "AXSearchField", "AXComboBox") else 1

    @staticmethod
    def _combo(a: Action) -> str | None:
        """The key combo a verb stands for, or None when the table has none for it."""
        if a.verb == "key" and pasteguard.is_paste_action(a):
            return a.text

        return SHORTCUTS.get(a.verb if a.text is None else f"{a.verb} {a.text}")

    def _send_shortcut(self, a, risk) -> Result:
        combo = self._combo(a)
        if combo is None:
            return Result(FAILED, a.line(), f"no shortcut for {a.verb!r}")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        allowed = self._hardware_input_allowed(a.line())
        if allowed is not None:
            return allowed
        refused = pasteguard.dispatch_refused(self, a, risk)
        if refused is not None:
            return refused
        refused = self._copy_refused(a, None, None)
        if refused is not None:
            return refused
        try:
            self._press(combo)
        except keys.KeyError_ as e:
            return Result(FAILED, a.line(), str(e))
        return Result(DONE, a.line(), risk=risk.kind if risk else None)

    def _do_copy(self, a, el, snap, risk) -> Result:
        """Put text on the clipboard: #N's label, a quoted text, or, for plain `copy`, what the app
        copies with the shortcut. A bare copy is read back: an unchanged clipboard fails, so the
        brain knows nothing was taken and can replan."""
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if a.text is not None:
            return self._put(a.line(), a.text)
        if el is not None:
            if not (el.label or "").strip():
                return Result(FAILED, a.line(), "the element has no text to copy")
            return self._put(a.line(), el.label)
        if self._opens_in_background():
            # In a window that is not in front the shortcut would copy from the user's app: what
            # is selected in the pinned window is read through accessibility. When the keyboard is
            # not in that window, the shortcut is never sent: the window is brought forward for this
            # one action (or nothing is done), the rule the pointer actions follow.
            field = self._focused_in_target()
            if field is None:
                if self._front_is_the_target_app():
                    return Result(FAILED, a.line(), "this needs the window in front")
                allowed = self._pointer_allowed(a.line())
                if allowed is not None:
                    return allowed
            else:
                if self._secure() or self._copy_handle_refused(field):
                    return Result(FAILED, a.line(), copyguard.COPY_REFUSAL)
                try:
                    chosen = self.reader.ax.attr_raw(field, "AXSelectedText")
                except Exception:  # noqa: BLE001
                    chosen = None
                if isinstance(chosen, str) and chosen:
                    return self._put(a.line(), str(chosen))
        refused = self._copy_refused(a, None, snap)
        if refused is not None:
            return refused
        before = clipboard.get()
        r = self._send_shortcut(a, risk)
        if r.status != DONE:
            return r
        now = self._clipboard_after(before)
        if self.stop.is_set():
            return Result(STOPPED, a.line())        # the user took the Mac back while it waited
        if now is None:
            return Result(FAILED, a.line(), clipboard.NOTHING_SELECTED, risk=risk.kind if risk else None)
        return Result(DONE, a.line(), clipboard.summarize(now, COPY_DETAIL_CHARS),
                      risk=risk.kind if risk else None)

    @staticmethod
    def _put(line: str, text: str) -> Result:
        if not clipboard.set(text):
            return Result(FAILED, line, "could not write to the clipboard")
        return Result(DONE, line, clipboard.summarize(text, COPY_DETAIL_CHARS))

    def _clipboard_after(self, before: str) -> str | None:
        """Wait for the app to answer the copy: the new text, or None when nothing changed."""
        deadline = time.monotonic() + CLIPBOARD_WAIT_S
        while True:
            now = clipboard.get()
            if now != before:
                return now
            if self.stop.is_set() or time.monotonic() >= deadline:
                return None
            time.sleep(CLIPBOARD_POLL_S)

    def _bare_text_target(self, a: Action, line: str, snap: Snapshot | None) -> tuple[Element | None, Result | None]:
        """Where a bare type or paste goes: the keyboard's own field, or the window's only one."""
        target = self._keyboard_element(snap)
        if target is not None:
            refused = self._refuse_text_control(target, line, is_focused=True)
            if refused is None:
                return controlaction.text_target(target), None
            return None, self._dialog_text_refusal(snap, line) or refused
        fields = controlaction.editable_text_fields(snap.elements) if snap is not None else []
        if len(fields) > 1:
            fields = [field for field in fields if self._refuse_text_control(field, line) is None] or fields
        if len(fields) == 1:
            return fields[0], None
        if fields:
            return None, Result(FAILED, line, controlaction.name_the_fields(fields))

        return None, self._dialog_text_refusal(snap, line)

    def _dialog_text_refusal(self, snap: Snapshot | None, line: str) -> Result | None:
        """Why a bare type or paste cannot land when the dialog in front holds no field for it."""
        if snap is None or controlaction.editable_text_fields(snap.elements):
            return None
        detail = controlaction.dialog_refusal(snap.dialog, snap.window, snap.texts)

        return None if detail is None else Result(FAILED, line, detail)

    def _keyboard_element(self, snap: Snapshot | None) -> Element | None:
        """The element the keyboard is in: the app's own focused element, else the read's flags."""
        elements = list(snap.elements) if snap is not None else []
        handle = self._live_focused_handle(snap)
        matched = next((element for element in elements
                        if element.handle is not None and element.handle == handle), None)
        if matched is not None:
            return matched

        return self._named_live_element(handle, snap) or controlaction.keyboard_element(elements, None)

    def _named_live_element(self, handle: object | None, snap: Snapshot | None) -> Element | None:
        """The app's own focused element as a read element, when its role is one that is acted on."""
        if handle is None:
            return None
        from .axtree import Element, is_secure_subrole, short_kind
        ax = self.reader.ax
        try:
            raw = ax.attrs(handle, ["AXRole", "AXTitle", "AXDescription", "AXSubrole", "AXEnabled"]) or {}
        except Exception:  # noqa: BLE001  an unreadable element cannot be named
            return None
        role, sub = str(raw.get("AXRole") or ""), str(raw.get("AXSubrole") or "")
        kind = short_kind(role, sub)
        if kind is None:
            return None
        label = next((str(raw[key]).strip() for key in ("AXTitle", "AXDescription")
                      if isinstance(raw.get(key), str) and str(raw[key]).strip()), "")
        secure = is_secure_subrole(sub)
        number = max((element.id for element in (snap.elements if snap is not None else ())), default=0) + 1
        return Element(number, role, "securefield" if secure else kind, label, subrole=sub,
                       secure=secure, handle=handle, focused=True,
                       enabled=reports_enabled(raw.get("AXEnabled")))

    def _verify_input(self, element: Element | None, snapshot: Snapshot | None, line: str) -> Result | None:
        if element is None:
            changed = self._verify_active_focus(snapshot, line)
            if changed is not None:
                return changed
            focused = self._keyboard_element(snapshot)
            return None if focused is None else self._refuse_text_control(focused, line, is_focused=True)

        changed = self._verify_target(element, snapshot, line, require_focus=True)
        if changed is not None:
            return changed

        return self._refuse_text_control(element, line)

    def _do_paste(self, a, el, snap, risk) -> Result:
        """Paste the clipboard with the same checks `type` makes and a revision-bound confirmation."""
        return pasteguard.perform_paste(self, pasteguard.PasteRequest(a, el, snap, risk))

    def _do_select(self, a, el, snap, risk) -> Result:
        if self._opens_in_background():
            done = self._select_all_behind(a)
            if done is not None:
                return done
            # The keyboard is not in the pinned window: a shortcut would select in whichever window
            # of the app has it. The window is brought forward for this one action, or nothing runs.
            if self._front_is_the_target_app():
                return Result(FAILED, a.line(), "this needs the window in front")
            allowed = self._pointer_allowed(a.line())
            if allowed is not None:
                return allowed
        return self._send_shortcut(a, risk)

    def _with_the_focus(self, a, snap):
        """Include the element the keys reach, as the read has it or named live."""
        combo = clipboard_shortcuts.normalized_keys(a.text or "")
        if snap is None or (a.verb == "key" and combo not in ("enter", "space")):
            return snap
        focus = self._live_focused_handle(snap)
        if focus is None:
            return snap
        matched = next((e for e in snap.elements if e.handle is not None and e.handle == focus), None)
        if matched is not None:
            return replace(snap, elements=[replace(e, focused=e is matched) for e in snap.elements])
        named = self._named_live_element(focus, snap)
        if named is None or not named.label:
            return snap
        named.in_web = self._in_a_page(focus)

        return replace(snap, elements=[*snap.elements, named])

    def _in_a_page(self, handle) -> bool:
        """Whether the element sits inside a web area, so its content is a page."""
        try:
            return any(self.reader.ax.attr_raw(above, "AXRole") == "AXWebArea"
                       for above in self._ancestors(handle, FOCUS_ANCESTORS)[1:])
        except Exception:  # noqa: BLE001  an unreadable tree is not a page
            return False

    def _focused_in_target(self):
        """The element the keyboard is in for the window a command is pinned to, or None."""
        pinned = command_target.current()
        if pinned is None:
            return None
        window = targetwindow.ask_window(self.reader, pinned.pid)
        if window is None:
            return None
        focus = livecontrol.focused_element(self.reader.ax, pinned.pid)
        if focus is None or not self._belongs_to_window(focus, window):
            return None
        return focus

    def _belongs_to_window(self, handle, window) -> bool:
        """Whether an element is the pinned window or something inside it: its own `AXWindow`, else
        the first window found walking up its parents."""
        for ancestor in self._ancestors(handle, WINDOW_ANCESTORS):
            if ancestor == window:
                return True
            try:
                named = self.reader.ax.attr_raw(ancestor, "AXWindow")
            except Exception:  # noqa: BLE001
                return False
            if named is not None:
                return named == window
        return False

    def _select_all_behind(self, a) -> Result | None:
        """Select the whole text of the field that has the keyboard in a window that is not in
        front, through accessibility: a shortcut would go to the app the user is in. None when the
        field does not say what it holds or does not take a selection (the shortcut is then tried)."""
        field, ax = self._focused_in_target(), self.reader.ax
        if field is None:
            return None
        try:
            text = ax.attr_raw(field, "AXValue")
            if not isinstance(text, str) or not text:
                return None
            length = len(text.encode("utf-16-le")) // 2            # accessibility counts as the system does
            make = getattr(ax.AS, "AXValueCreate", None)
            whole = make(ax.AS.kAXValueCFRangeType, (0, length)) if make is not None else (0, length)
            if ax.set_attr(field, "AXSelectedTextRange", whole) not in (0, None, True):
                return None
        except Exception:  # noqa: BLE001
            return None
        return Result(DONE, a.line(), "selected in its window")

    def _replace_live_field(self, a: Action, el: Element | None, snap: Snapshot | None, text: str) -> Result | None:
        """Write the live focused field's own content through accessibility, or None to type it.

        A window that is behind cannot take keys, so its focused field is written here. In front it
        happens only for an editor that selected its whole value, so the text takes its place.
        """
        if a.target is not None or el is None or el.handle is None or el.seen:
            return None
        if el.handle != self._live_focused_handle(snap) or self._secure():
            return None
        behind = command_target.is_target_behind(self.reader)
        if not behind and not backgroundedit.selection_takes_text(self.reader.ax, el.handle, text):
            return None

        edit = backgroundedit.TextEdit(el.handle, text,
                                       lambda: self._secure() or el.handle != self._live_focused_handle(snap))
        edited = backgroundedit.replace_text(self.reader.ax, edit)
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if edited is None:
            return Result(FAILED, a.line(), "the focused field is not an editable text field") if behind else None
        if not edited:
            return Result(FAILED, a.line(), "the focused field did not take the text") if behind else None
        held = backgroundedit.attribute_text(self.reader.ax, el.handle, "AXValue") or text

        return Result(DONE, a.line(), f'the focused field now holds "{quote_field(held, FIELD_DETAIL_CHARS)}"')

    def _typed_field_detail(self, a: Action, el: Element | None, risk: Risk | None) -> str:
        """What a bare type left in the live field, so a value that came out wrong is visible."""
        if a.target is not None or el is None or el.handle is None or not controlaction.is_text_input(el):
            return ""
        if el.secure or self._secure() or (risk is not None and risk.kind == "credentials"):
            return ""

        held = backgroundedit.attribute_text(self.reader.ax, el.handle, "AXValue")

        return "" if held is None else f'the focused field now holds "{quote_field(held, FIELD_DETAIL_CHARS)}"'

    # ---- an element's own menu (what a secondary click shows) -------------------------------

    def _actions(self, handle) -> list[str]:
        """The accessibility actions an element says it takes."""
        try:
            got = self.reader.ax.AS.AXUIElementCopyActionNames(handle, None)
        except Exception:  # noqa: BLE001
            return []
        names = got[1] if isinstance(got, tuple) and len(got) > 1 else got
        return [str(n) for n in (names or [])]

    def _ancestors(self, handle, n: int = MENU_ANCESTORS) -> list:
        """The element and up to `n` of the elements it is inside, nearest first."""
        chain, ax = [], self.reader.ax
        while handle is not None and len(chain) <= n:
            chain.append(handle)
            try:
                handle = ax.attr_raw(handle, "AXParent")
            except Exception:  # noqa: BLE001
                break
        return chain

    def _do_menu(self, a, el, snap, risk) -> Result:
        """Show the element's menu through accessibility or by a verified click, and read the menu it shows."""
        chain = self._ancestors(el.handle)
        if a.start is not None:
            clicked = self._do_point(a, el, snap, risk)
            if clicked.status != DONE:
                return clicked
            return self._read_open_menu(a, chain, snap, risk, "pixel", surface.point_inside(el.frame, a.start))
        if el.seen or el.handle is None:
            return Result(FAILED, a.line(), "an element read from the pixels has no menu that can be read")
        if not self._point_at(el, snap):
            return Result(STOPPED, a.line())
        is_copy_action = copyguard.is_copy_action(a, el, snap)
        if is_copy_action:
            refused = self._copy_refused(a, el, snap)
            if refused is not None:
                return refused
        changed = self._verify_target(el, snap, a.line()) or pasteguard.dispatch_refused(self, a, risk, el, snap)
        if changed is not None:
            return changed
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        AS = self.reader.ax.AS
        asked = None
        if "AXShowMenu" in self._actions(el.handle):
            asked = el.handle
        elif el.role in ("AXRow", "AXCell") and not el.in_web and len(chain) > 1:
            # A row of a list has no menu of its own: the list shows the menu of its selection.
            lists = [h for h in chain[1:4] if "AXShowMenu" in self._actions(h)]
            if lists and self._select_row(el):
                time.sleep(0.05)
                asked = lists[0]
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if asked is not None:
            err = AS.AXUIElementPerformAction(asked, "AXShowMenu")
            err = err[0] if isinstance(err, tuple) else err
            if err not in (0, AX_CANNOT_COMPLETE):
                asked = None
        if asked is None:
            if pasteguard.is_paste_action(a, el, snap):
                return Result(FAILED, a.line(), "a paste menu cannot be shown by a click; nothing was clicked")
            if is_copy_action:
                return Result(FAILED, a.line(), "a copy or cut menu cannot be shown by a click; nothing was clicked")
            if not (el.frame and el.frame[2] > 0 and el.frame[3] > 0):
                return Result(FAILED, a.line(), "the element has no menu and no place to click")
            x, y = self._grip(el)
            if not self._hit_verifies(el, x, y, snap):
                return Result(FAILED, a.line(), "the element has no menu action and is not what is at its place; nothing was clicked")
            allowed = self._pointer_allowed(a.line())
            if allowed is not None:
                return allowed
            if self.stop.is_set():
                return Result(STOPPED, a.line())
            if not self._click(x, y, button="right"):
                return Result(STOPPED, a.line())
            return self._read_open_menu(a, chain, snap, risk, "pixel", (x, y))
        return self._read_open_menu(a, chain, snap, risk, None)

    def _read_open_menu(self, a, handles, snap, risk, fallback, point=None) -> Result:
        """Find the menu the app is showing and note it: both forms of `menu` end here."""
        from . import menus
        pid = (snap.app or {}).get("pid") if snap is not None else None
        lookup = menus.MenuLookup(self.reader, handles, pid, MENU_WAIT_S, MENU_POLL_S, self.stop.is_set, point)
        owner = menus.note_open_menu(lookup)
        if owner is None:
            if self.stop.is_set():
                return Result(STOPPED, a.line())
            if a.start is not None:
                # The secondary click at the point is the action: a menu it does not show is not a failure.
                return Result(DONE, a.line(), "no readable menu appeared", fallback=fallback, risk=risk.kind if risk else None)
            if fallback:
                # Something open that cannot be read is closed, so the next action does not land in it.
                self._press("escape")
            return Result(FAILED, a.line(), MENU_NONE_AT_POINT)
        return Result(DONE, a.line(), "its menu is open", fallback=fallback, risk=risk.kind if risk else None)

    # ---- selecting words inside a text ------------------------------------------------------

    @staticmethod
    def _find_text(value: str, text: str) -> tuple[int, int]:
        """Where `text` is in `value`: (start, length) in characters, (-1, 0) when it is not.
        Exact first; then without regard to case; then with any run of spaces between words."""
        return text_selection.find_text(value, text)

    @staticmethod
    def _text_range(location: int, length: int):
        """The value accessibility takes for a range of text."""
        from .host import text as host_text
        return host_text.text_range(location, length)

    def _live_focused_handle(self, snap: Snapshot | None) -> object | None:
        """The app's own focused element, or None when it cannot be read."""
        pid = (snap.app or {}).get("pid") if snap is not None else None

        return livecontrol.focused_element(getattr(self.reader, "ax", None), int(pid)) if pid else None

    def _do_select_text(self, a, el, snap, risk) -> Result:
        """Select exactly these words in the text that has the keyboard, or in #N. Done through
        accessibility (no pointer, no keys), and checked: it is done only when the app says the
        keyboard ended in that text and the words read back selected. A secure field is never read."""
        ax = self.reader.ax
        fallback = None
        if el is not None:
            if el.seen or el.handle is None:
                return Result(FAILED, a.line(), "an element read from the pixels has no text that can be selected")
            if el.secure:
                return Result(FAILED, a.line(), "what a secure field holds is never read")
            fallback, refused = self._focus(a, el, snap, risk, check_secure=False)
            if refused is not None:
                return refused
            handle = el.handle
        else:
            focused = self._keyboard_element(snap)
            handle = focused.handle if focused is not None else self._live_focused_handle(snap)
            if handle is None:
                return Result(FAILED, a.line(), "no text has the keyboard")
            if focused is not None and focused.secure:
                return Result(FAILED, a.line(), "what a secure field holds is never read")
        page_detail = text_selection.page_absent_detail(snap.texts, a.text or "") if el is None else ""
        sub = str(ax.attr(handle, "AXSubrole") or "")
        if sub in set(safety_rules().get("secure_subroles") or []) or self._secure():
            return Result(FAILED, a.line(), "what a secure field holds is never read")
        # Posted keys reach the document late, so the words are looked for more than once.
        deadline = time.monotonic() + TEXT_ARRIVES_S
        while True:
            value = verify.field_text(ax, handle)
            if not isinstance(value, str):
                return Result(FAILED, a.line(), "this element has no text that can be selected")
            at, n = self._find_text(value, a.text or "")
            if at >= 0 or time.monotonic() >= deadline or self.stop.is_set():
                break
            time.sleep(0.05)
        if at < 0:
            return Result(FAILED, a.line(), page_detail if el is None else text_selection.absent_detail(value))
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        location, length = text_selection.utf16_range(value, at, n)
        if ax.set_attr(handle, "AXSelectedTextRange", self._text_range(location, length)) != 0:
            return Result(FAILED, a.line(), "this text does not let a part of it be selected")
        now = verify.field_text(ax, handle, "AXSelectedText")
        chain = self._ancestors(self._live_focused_handle(snap), FOCUS_ANCESTORS) if el is not None else [handle]
        is_matching = text_selection.is_selection_matching(value, (at, n), now)
        detail = text_selection.selection_detail(handle, chain, is_matching)
        if detail:
            return Result(FAILED, a.line(), detail)
        return Result(DONE, a.line(), "selected", fallback=fallback, risk=risk.kind if risk else None)

    def _do_back(self, a, el, snap, risk) -> Result:
        return self._send_shortcut(a, risk)

    def _do_forward(self, a, el, snap, risk) -> Result:
        return self._send_shortcut(a, risk)

    def _do_tab(self, a, el, snap, risk) -> Result:
        return self._send_shortcut(a, risk)

    def _do_window(self, a, el, snap, risk) -> Result:
        """Put the front window on a side of its screen, over all of it, or centred.

        The window's own size is read before and after: the action is done only when it ends where
        it was put, within TOLERANCE_POINTS. A window the system moved elsewhere is put back and
        read again, and fails saying it was put back only when it really is. A window that cannot
        be moved or resized, or one whose screen cannot be read, fails with the reason.
        """
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        allowed = self._pointer_allowed(a.line())
        if allowed is not None:
            return allowed
        windows = self.windows or _mac_windows(self.reader)
        outcome = move_window(windows, a.text or "", self.stop.is_set)
        risk_kind = risk.kind if risk and outcome.status == DONE else None
        return Result(outcome.status, a.line(), outcome.detail, risk=risk_kind)

    def _do_focus(self, a, el, snap, risk) -> Result:
        """Give the keyboard focus to an element without typing, so the next `paste` lands there."""
        if el is None:
            return Result(FAILED, a.line(), f"no element #{a.target} in the snapshot")
        _fallback, refused = self._focus(a, el, snap, risk, check_secure=False)
        if refused is not None:
            return refused
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        return Result(DONE, a.line())

    def _do_key(self, a, el, snap, risk) -> Result:
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if pasteguard.is_paste_action(a):
            return self._do_paste(a, el, snap, risk)
        refused = self._copy_refused(a, el, snap)
        if refused is not None:
            return refused
        combo = (a.text or "").replace(" ", "").lower()
        if not self.dry_run and combo in PLAYER_CONTROLS:
            return self._do_player_key(a, snap, risk, combo)
        if snap is not None and getattr(snap, "dialog", "") and combo in (axtree_rules().get("not_while_dialog") or []):
            # Saving again while the save dialog is open left TextEdit waiting for itself, for ever.
            return Result(FAILED, a.line(), "a dialog is open in this window: it has to be answered or closed first")
        if (delivered := self._deliver_in_target(a.line(), key_request(self.reader, a.text or ""))) is not None:
            return delivered
        allowed = self._hardware_input_allowed(a.line())
        if allowed is not None:
            return allowed
        moves_focus = a.target is None and controlaction.key_only_dismisses_or_moves(a.text or "")
        changed = (self._verify_active_focus(snap, a.line(), check_focus=not moves_focus)
                   or pasteguard.dispatch_refused(self, a, risk, el, snap))
        if changed is not None:
            return changed
        if (risk or getattr(self._ctx, "drawing_edit", None)) and not self._same_selection(snap, is_erase(a)):
            return Result(STALE, a.line(), "the selection changed before the key")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        refused = self._copy_refused(a, el, snap)
        if refused is not None:
            return refused
        try:
            self._press(a.text or "")
        except keys.KeyError_ as e:
            return Result(FAILED, a.line(), str(e))
        if a.target is None:
            # The app took its own key: its window being gone is no longer a reason to stop.
            command_target.forget_closed()
        return Result(DONE, a.line(), risk=risk.kind if risk else None)

    def _do_player_key(self, a, snap, risk, combo: str) -> Result:
        """One control of a video page: the page's own key when a video page is in front and a
        text field does not have the keyboard, else the Mac's media key where the control has one."""
        control, media = PLAYER_CONTROLS[combo]
        own = self._page_player_key(control)
        if own and not self._field_has_keyboard(snap):
            want = PLAYER_WANTS.get(combo)
            if want and self._player_is(want, snap):
                return Result(DONE, a.line(), f"the player is already {want}", risk=risk.kind if risk else None)
            return self._press_key(a, own, f"the page's own key ({own})", risk)
        if media:
            return self._press_key(a, media, "", risk)
        if own:
            return Result(FAILED, a.line(), "a text field has the keyboard: the page's key was not typed")
        return Result(FAILED, a.line(), "the page in front has no key for this control")

    def _player_is(self, state: str, snap) -> bool:
        """Whether the player of the page in front is seen to be in `state` already: one of its
        buttons has a name it only has in that state. False when it cannot be told (a site whose
        names are not known, a player whose buttons are not on screen): then the key is pressed."""
        try:
            from .context import front_url
            from .fast import site_fact
            names = (site_fact(front_url(self.reader), "player_states") or {}).get(state) or ()
            if not names:
                return False
            if snap is None:
                from . import axtree
                snap = axtree.capture(self.reader, menus=False)
            wanted = {str(n).casefold() for n in names}
            return any(e.label.casefold() in wanted for e in snap.elements)
        except Exception:  # noqa: BLE001
            return False

    def _press_key(self, a, combo: str, detail: str, risk) -> Result:
        try:
            self._press(combo)
        except keys.KeyError_ as e:
            return Result(FAILED, a.line(), str(e))
        return Result(DONE, a.line(), detail, risk=risk.kind if risk else None)

    def _field_has_keyboard(self, snap) -> bool:
        """Whether a text field, not the page, has the keyboard, so a player key would be typed."""
        if snap is None:
            return False
        return any(e.focused and controlaction.is_text_input(e) for e in snap.elements)

    def _page_player_key(self, control: str) -> str:
        """The page's own key for one player control, when a browser is in front on a site whose
        keys are known (data/sites.yaml: player_keys). The Mac's media key is for players: with
        nothing playing it opens Music, which is not what "pause the video" asks for."""
        try:
            from .context import front_url
            from .fast import player_key
            front = self.reader.front() or {}
            if not apps.is_browser(front.get("path") or ""):
                return ""
            return player_key(front_url(self.reader), control)
        except Exception:  # noqa: BLE001
            return ""

    def _do_scroll(self, a, el, snap, risk) -> Result:
        """Move the page in front, or bring a known element into view: the agent can only act
        on what is on the screen, so this is how anything further down becomes visible."""
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if self.scroller is None:
            self.scroller = Scroller()
        if (delivered := self._deliver_in_target(a.line(), scroll_request(self.reader, el, a.text or ""))) is not None:
            return delivered
        if a.target is not None:
            if el is None or el.handle is None:
                return Result(FAILED, a.line(), f"no live element for #{a.target}")
            if not self.scroller.reveal(self.reader.ax, el.handle, should_stop=self.stop.is_set):
                if self.stop.is_set():
                    return Result(STOPPED, a.line())
                return Result(FAILED, a.line(), "the app did not scroll the element into view")
            return Result(DONE, a.line())
        direction = a.text or ""
        allowed = self._pointer_allowed(a.line())
        if allowed is not None:
            return allowed
        self._aim_scroll(snap)
        if self.stop.is_set():
            return Result(STOPPED, a.line(), "stopped while scrolling")
        if command_target.is_target_behind(self.reader):
            return Result(FAILED, a.line(), "this needs the window in front")
        outcome = scroll_page(FrontPage(self.scroller, self.reader, self._press, self.stop.is_set), direction)
        if self.stop.is_set():
            return Result(STOPPED, a.line(), "stopped while scrolling")
        return Result(outcome.status, a.line(), outcome.detail)

    def _aim_scroll(self, snap) -> None:
        """The wheel turns whatever is under the pointer, which may be another window (it once
        scrolled the terminal behind the browser). So the pointer is first put over the content
        of the window in front: the page when there is one, else the middle of the window."""
        if self.dry_run:
            return
        if snap is None:
            try:
                from . import axtree
                snap = axtree.capture(self.reader, menus=False, max_nodes=300, budget_s=0.3)
            except Exception:  # noqa: BLE001
                return
        area = self._window_frame(snap)
        zone = compute_scroll_zone(area, snap.elements)
        if zone is None:
            return
        x, y = self._pointer_input().pointer_position()
        if zone[0] + 8 <= x <= zone[0] + zone[2] - 8 and zone[1] + 8 <= y <= zone[1] + zone[3] - 8:
            return                                                        # already over it
        if command_target.is_target_behind(self.reader):
            return
        self._pointer_input().glide_to(zone[0] + zone[2] / 2, zone[1] + zone[3] / 2, 120,
                                       should_stop=self.stop.is_set)

    def _select_row(self, el) -> bool:
        """Make this row the selection of its list, and the only one: what was selected before is
        let go (marking it selected on top of another row made the next drag carry both)."""
        ax = self.reader.ax
        parent = el.handle
        for _ in range(4):
            parent = ax.attr_raw(parent, "AXParent")
            if parent is None:
                break
            if ax.attr(parent, "AXRole") in ("AXOutline", "AXTable", "AXList", "AXBrowser"):
                row = el.handle if el.role == "AXRow" else ax.attr_raw(el.handle, "AXParent")
                if row is not None and ax.set_attr(parent, "AXSelectedRows", [row]) == 0:
                    return True
                break
        return ax.set_attr(el.handle, "AXSelected", True) == 0

    @staticmethod
    def _grip(el: Element) -> tuple[float, float]:
        return grip(el)

    def _do_drag(self, a, el, snap, risk) -> Result:
        """Move element A onto element B, or by an offset: press on A, glide with the button
        held, release. The destination is checked like the source, because dropping onto the
        Trash or a send zone is a risk the gate has already asked about (runtime/safety.py)."""
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if el is None:
            return Result(FAILED, a.line(), f"no element #{a.target} in the snapshot")
        b = snap.get(a.target2) if snap is not None and a.target2 is not None else None
        if b is None and a.target2 is None and el.kind in ("row", "cell", "file", "icon"):
            if (snap.app or {}).get("bundle_id") == "com.apple.finder":
                return Result(FAILED, a.line(), "a file drag needs a named destination")
        if a.target2 is not None and b is None:
            return Result(FAILED, a.line(), f"no element #{a.target2} in the snapshot")
        for name, target in (("", el), ("destination ", b)):
            if target is None:
                continue
            if not target.enabled:
                return Result(FAILED, a.line(), f"the {name}element is disabled")
            if target.seen:
                continue

            raw = self._control_attributes(target) if target.handle is not None else {}
            if not reports_enabled(raw.get("AXEnabled")):
                return Result(FAILED, a.line(), f"the {name}element is disabled")
            if not self._still_same(target, raw):
                return Result(STALE, a.line(), f"the {name}element changed since it was read")
        self._reveal(el, snap)                     # A first: what is touched has to be visible
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if b is not None:
            self._reveal(b, snap)                  # and its destination too
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        for name, target in (("", el), ("destination ", b)):
            if target is None:
                continue
            if target.seen and not seencheck.has_usable_frame(target):
                return Result(STALE, a.line(), seencheck.STALE_SEEN)
            f = target.frame
            if not (f and f[2] > 0 and f[3] > 0):
                return Result(FAILED, a.line(), f"the {name}element has no place on the screen")
        if not self._point_at(el, snap):           # the ring on A and the pointer at its centre
            return Result(STOPPED, a.line())
        for name, target in (("", el), ("destination ", b)):
            if target is None:
                continue
            changed = self._verify_target(target, snap, a.line())
            if changed is not None:
                if changed.status == STALE:
                    changed.detail = f"the {name}element changed during the drag"
                return changed
        if self.stop.is_set():                     # stopped while the pointer was on its way
            return Result(STOPPED, a.line())
        x1, y1 = self._grip(el)
        if el.kind in ("row", "cell") and not el.in_web and not el.seen:
            if not self._select_row(el):
                return Result(FAILED, a.line(), "the drag source could not be selected")
            self.reader.pump(0.12)
        if b is not None:
            x2, y2 = self._grip(b)
        elif a.start is not None and a.end is not None:
            points = surface.points_inside(self.point_origin or el.frame, a.start, a.end)
            if points is None:
                return Result(FAILED, a.line(), f"a point is outside the element, which is {round(el.frame[2])} wide and {round(el.frame[3])} high")
            x1, y1, x2, y2 = points
        else:
            x2, y2 = x1 + (a.dx or 0), y1 + (a.dy or 0)
        allowed = self._pointer_allowed(a.line())
        if allowed is not None:
            return allowed
        for endpoint in (el, b):
            changed = self._verify_target(endpoint, snap, a.line())
            if changed is not None:
                return changed

        if a.dx is not None and (snap.binding or risk):
            from . import axtree

            current = axtree.capture(self.reader, menus=False)
            if current.binding != snap.binding or not offset_matches(a, snap, current):
                return Result(STALE, a.line(), "the offset destination changed before the drag")

        changed = self._seen_dispatch_changed(a, snap, a.line())
        if changed is not None:
            return changed
        if snap.app.get("bundle_id") == "com.apple.finder" and self._needs_file_guard(el, risk):
            screen = getattr(self.reader.ax, "element_at", None)
            guard = FinderGuard(self.reader.ax if screen else FinderScreen(self.reader.ax), snap.app.get("pid"))
            if b is None or not guard.matches(el, b):
                return Result(STALE, a.line(), "the Finder source or destination could not be verified")

        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if command_target.is_target_behind(self.reader):
            return Result(FAILED, a.line(), "this needs the window in front")
        stopped = self._pointer_input().drag(x1, y1, x2, y2, should_stop=self.stop.is_set) is False
        if stopped or self.stop.is_set():
            return Result(STOPPED, a.line(), "stopped while dragging")
        return Result(DONE, a.line(), self._drag_effect(el, b), risk=risk.kind if risk else None)

    @staticmethod
    def _needs_file_guard(source: Element, risk: Risk | None) -> bool:
        return source.kind in ("row", "cell", "file", "icon") or bool(risk and risk.kind == "install")

    def _drag_effect(self, el, b) -> str:
        """What a drag of a row onto another did, read from the list afterwards: whoever planned
        it must know that the row is gone because it moved, not because something broke (a
        planner once undid a move that had worked)."""
        if b is None or self.dry_run or el.kind not in ("row", "cell") or el.in_web or el.seen:
            return ""
        name = (el.label or "").split(" | ", 1)[0].strip()
        if not name:
            return ""
        try:
            from . import axtree
            self.reader.pump(0.45)
            after = axtree.capture(self.reader, menus=False, max_nodes=900, budget_s=0.6)
        except Exception:  # noqa: BLE001
            return ""
        still = any(e.kind in ("row", "cell") and (e.label or "").split(" | ", 1)[0].strip() == name for e in after.elements)
        return f'nothing moved: "{name}" is still in this list' if still else f'moved: "{name}" is no longer in this list'
