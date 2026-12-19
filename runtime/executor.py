"""Run one action line on the Mac through the Accessibility API.

    ex = Executor(reader, confirmer, stop)
    result = ex.run(action, snapshot, lang_code)

Order of checks, for every action: stop flag -> target exists in the snapshot and is editable
for input -> the live element still is what the brain saw (role and label re-read; refused as
`stale` when it changed) -> safety gate (one confirmation bound by `action_fingerprint` and
spent once, so an answer never carries over) -> target, front app, focus and secure state are
checked again after a dialog and after motion -> act, checking stop before every effect.

While it acts, physical mouse or keyboard input stops it (runtime/takeover.py); the watcher
is not armed while the confirmation dialog is up, where a click is the user's answer.

A coordinate click is used only when an element has a frame and the app says it has no
AXPress action for it; the result then says fallback="pixel". An element that is gone, or
an app that did not answer, is never clicked at its old coordinates.

Statuses: done | failed | stale | refused (the user said no, or nobody could be asked) |
stopped | dry_run | noop (draw / note / erase / done / read / answer: nothing to execute here).

A few verbs are only a system shortcut (`copy`, `paste`, `select all`, `back`, `forward`, the
tab keys): SHORTCUTS holds the key combo for each, so another operating system can supply its
own. `copy #N` and `copy "text"` never touch the screen: they write the clipboard directly.
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, replace

from vendor.opendive.mac import tree as T

from . import apps, backgroundedit, capabilities, clipboard, controlaction, handback, keys
from . import pointrules, pointwords, surface, vision
from . import environment
from . import lang as L
from . import me
from . import target as command_target
from .actions import Action
from .axtree import Element, Snapshot, TEXT_ROLES, safety_rules, plain
from .consent import focus_matches, selection_matches
from .controls import reports_enabled
from .droprisk import grip, offset_matches
from .finderguard import FinderGuard, FinderScreen
from .safety import Confirmer, Consent, DenyAll, Risk, StopFlag, action_fingerprint, classify, is_erase
from .safety import question as risk_question
from .scroll import Scroller
from .windows import TOLERANCE_POINTS, Placement, place

DONE, FAILED, STALE, REFUSED, STOPPED, DRY, NOOP = "done", "failed", "stale", "refused", "stopped", "dry_run", "noop"
AX_CANNOT_COMPLETE, AX_INVALID_ELEMENT = -25204, -25202
AX_ACTION_UNSUPPORTED = -25206
_AX_LIVE_ATTRS = ["AXRole", "AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp",
                  "AXEnabled", "AXFocused", "AXSubrole", "AXReadOnly", "AXEditable",
                  "AXMenuItemMarkChar"]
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
WINDOW_ANCESTORS = 16       # how far up from an element its enclosing window is looked for
# How long words that were just typed are given to show up in the text they were typed into.
TEXT_ARRIVES_S = 0.8

# A plain `copy` is an asynchronous request to the app: the pasteboard changes a moment later.
CLIPBOARD_WAIT_S = 0.3
CLIPBOARD_POLL_S = 0.02
COPY_DETAIL_CHARS = 200     # what the caller is told was copied: enough to name it, not the whole page


@dataclass
class Result:
    status: str
    action: str
    detail: str = ""
    fallback: str | None = None
    risk: str | None = None
    ms: float = 0.0
    label: str = ""            # the label of the element it acted on, for what a client shows
    app: str = ""              # the app it acted in, for what a client shows

    @property
    def ok(self) -> bool:
        return self.status in (DONE, DRY, NOOP)


def _mac_windows(reader):
    """The real Mac's window collaborator, imported lazily so tests never load AppKit."""
    from .mac_windows import MacWindows
    return MacWindows(reader)


def window_script(app: str, kind: str, frame: list[float], title: str, url: str) -> str:
    """The AppleScript that loads `url` in the one window of a browser that is at `frame`
    ([x, y, w, h] in screen points) and, when several are there, whose title begins the window's
    title as accessibility gives it; it answers "ok", or "no" when that is not exactly one window."""
    def quoted(text: str) -> str:
        return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'

    x, y, w, h = (int(round(v)) for v in frame)
    tab, name = ("current tab", "name") if kind == "safari" else ("active tab", "title")
    return (f"tell application {quoted(app)}\n"
            f" set there to {{}}\n"
            f" repeat with w in windows\n"
            f"  if (bounds of w) is {{{x}, {y}, {x + w}, {y + h}}} then set end of there to (id of w)\n"
            f" end repeat\n"
            f" if (count of there) > 1 then\n"
            f"  set matching to {{}}\n"
            f"  repeat with n in there\n"
            f"   set its_title to ({name} of (first window whose id is (contents of n))) as text\n"
            f"   if its_title is not \"\" and {quoted(title)} starts with its_title then set end of matching to (contents of n)\n"
            f"  end repeat\n"
            f"  set there to matching\n"
            f" end if\n"
            f" if (count of there) is not 1 then return \"no\"\n"
            f" set URL of {tab} of (first window whose id is (item 1 of there)) to {quoted(url)}\n"
            f" return \"ok\"\n"
            f"end tell")


def _browser_scripting_kind(browser_path: str) -> str | None:
    """How this browser is scripted (data/fast.yaml: browser_scripting), or None."""
    try:
        from Foundation import NSBundle
        bundle_id = str(NSBundle.bundleWithPath_(browser_path).bundleIdentifier())
    except Exception:
        return None
    from .fast import config
    return (config().get("browser_scripting") or {}).get(bundle_id)


def _restore(window, windows, original) -> None:
    """Put the window back where it was before a move the system clamped to another size."""
    placement = Placement(*original[:4])
    windows.move(window, placement, original)


def _arrived(now, wanted) -> bool:
    """Whether the window is where it was asked to be, within TOLERANCE_POINTS."""
    if now is None:
        return False
    return all(abs(got - asked) <= TOLERANCE_POINTS for got, asked in zip(now, wanted))


def _frame_text(frame) -> str:
    """The frame as it is told to the user, in points: "x, y, width, height"."""
    if frame is None:
        return "an unknown place"
    return ", ".join(f"{value:.0f}" for value in frame)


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


def _reports_focused(value: object) -> bool:
    """Whether a control's own AXFocused attribute says the keyboard is in it. The accessibility
    bridge reports a true focus as a boolean and sometimes as the number 1 or its string."""
    if value is True:
        return True
    return isinstance(value, (int, str)) and not isinstance(value, bool) and str(value).strip() == "1"


class Executor:
    scroller: Scroller | None = None    # made on the first scroll; a test puts a fake here

    def __init__(self, reader, confirmer: Confirmer | None = None, stop: StopFlag | None = None,
                 dry_run: bool = False, overlay=None, takeover=None, windows=None,
                 read_point: pointrules.ReadPoint | None = None):
        self.reader = reader
        self.read_point = read_point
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

    # ---------------------------------------------------------------- public
    def _acted_on(self, snap: Snapshot | None) -> str | None:
        """The app the next events are for: the one that was read, or with no read the one in front."""
        if snap is not None:
            return (snap.app or {}).get("bundle_id")
        if self.dry_run:
            return None
        try:
            import AppKit
            front = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
            return str(front.bundleIdentifier()) if front is not None else None
        except Exception:  # noqa: BLE001 - not knowing leaves the events as they have always been sent
            return None

    def run(self, action: Action, snap: Snapshot | None, lang_code: str, wait: bool = True) -> Result:
        """wait=False: open_app returns as soon as the launch is requested (the fast path, which
        runs off the main thread; `wait_front` is then called from the main thread)."""
        self._ctx.wait, self._ctx.lang, self._ctx.text = wait, lang_code, None
        self._ctx.brought_forward = False
        self._ctx.handback = None
        self._ctx.expected_editor = None
        keys.acting_on(self._acted_on(snap))
        t0 = time.perf_counter()
        try:
            r = self._run(action, snap, lang_code)
        finally:
            self._give_front_back()
        if snap is not None and action.target is not None:
            element = snap.get(action.target)
            if element is not None:
                r.label = " ".join((element.label or "").split())
        if snap is not None and (snap.app or {}).get("name"):
            r.app = str((snap.app or {}).get("name"))
        if r.ok and getattr(self._ctx, "brought_forward", False):
            r.detail = (r.detail + "; " if r.detail else "") + "brought to the front for this"
        r.ms = round((time.perf_counter() - t0) * 1e3, 1)
        if not self.dry_run and action.verb not in ("done", "wait", "read", "look", "answer", "draw", "note", "erase", "confirm"):
            from . import axtree
            axtree.forget_menus()                     # what was just done may have changed what the menus offer
        return r

    def _ask(self, risk: Risk, lang_code: str) -> bool:
        """The user's yes or no to one action. The takeover watcher is paused: the click on the
        dialog is the answer, not the user taking the Mac back."""
        question = risk_question(risk, lang_code)
        pause = getattr(self.takeover, "paused", None)
        if pause is None:
            return self.confirmer.ask(question, risk, lang_code)
        with pause():
            return self.confirmer.ask(question, risk, lang_code)

    def _resolve_text(self, a: Action, el, line: str) -> Result | None:
        """Fill an action's placeholders for the user's own data before the keys are sent. A
        password only goes into a password field, and a placeholder nothing answers fails with
        nothing typed."""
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
        """The process keys go to: the pinned target, or None for whatever has the keyboard."""
        pinned = command_target.current()
        if pinned is None or not command_target.is_enabled():
            return None
        return pinned.pid

    def _press(self, combo: str) -> bool:
        pid = self._key_process()
        if pid is None:
            return keys.press(combo)
        return keys.press(combo, pid=pid)

    def _type_text(self, text: str) -> bool:
        pid = self._key_process()
        if pid is None:
            return keys.type_text(text, chunk=self._typing_chunk(), should_stop=self.stop.is_set)
        return keys.type_text(text, chunk=self._typing_chunk(), should_stop=self.stop.is_set, pid=pid)

    def _opens_in_background(self) -> bool:
        """Whether what is opened must not take the screen from the app the user is in."""
        return command_target.is_target_behind(self.reader)

    def _pointer_allowed(self, line: str) -> Result | None:
        """None when the pointer may act; a result to give back when it may not.

        The pointer and the wheel go to whatever is under them, which in a window that is not in
        front is another app's window. So the target's window is brought forward first, for this
        action only (`_give_front_back`), or the action fails without touching anything. A front
        that cannot be given back (the target's own app in another window, or an app the system
        does not name) is not taken: the action fails instead.
        """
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
        if not pinned.bring_forward(self.reader):
            return Result(FAILED, line, "the window could not be brought to the front")
        self._ctx.brought_forward = True
        return None

    def _hardware_input_allowed(self, line: str) -> Result | None:
        """None when the keys may be posted; a result to give back when the target app takes input
        only at the hardware's level (data/fast.yaml: input.hardware_apps) and its window is not in
        front: such events reach whatever is in front, so the window is brought forward for this
        action only or the action fails without sending anything."""
        if not keys.is_hardware_app() or not command_target.is_target_behind(self.reader):
            return None
        return self._pointer_allowed(line)

    def _front_is_the_target_app(self) -> bool:
        """Whether the app already in front is the target's own app, in another window. Bringing the
        pinned window forward then cannot be given back (runtime/handback.py remembers another app
        only), so an action that would do it fails instead of leaving the person in another window."""
        pinned = command_target.current()
        if pinned is None:
            return False
        front = command_target.actual_front(self.reader)
        return bool(front) and int(front.get("pid") or 0) == pinned.pid

    _background_pointer: handback.Pointer = keys

    def _give_front_back(self) -> None:
        """After an action that brought the target forward, whatever its outcome: the user's app
        gets the front back and the pointer goes back where the user left it."""
        taken = getattr(self._ctx, "handback", None)
        self._ctx.handback = None
        if taken is not None and not self.stop.is_set():
            handback.give_back(self.reader, taken, self._background_pointer)

    # ---------------------------------------------------------------- internals
    def _run(self, a: Action, snap: Snapshot | None, lang_code: str) -> Result:
        line = a.line()
        self.consent.clear()                         # no answer survives into another action
        if self.stop.is_set():
            return Result(STOPPED, line)
        if command_target.window_closed():
            return Result(FAILED, line, command_target.WINDOW_CLOSED)
        pinned = command_target.current()
        if pinned is not None and not pinned.is_alive(self.reader):
            command_target.mark_closed()
            return Result(FAILED, line, command_target.WINDOW_CLOSED)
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
            focused = self._focused_element(snap)
            if focused is not None:
                refused = self._refuse_text_control(focused, line, is_focused=True)
                if refused is not None:
                    return refused
        if a.verb == "type" and el is None and not self.dry_run and self._background_finder() is not None:
            self._ctx.expected_editor = self._expected_editor(snap)
        if a.verb in ("type", "paste"):
            refused = self._resolve_text(a, el, line)
            if refused is not None:
                return refused

        if a.verb == "confirm":
            # A model may say it wants a confirmation, but it neither words the question nor
            # collects the answer: the gate below asks about the action itself.
            return Result(NOOP, line, "the runtime asks about each risky action itself")
        judged, pointed = snap, None
        if el is not None and el.kind == surface.SURFACE_KIND and a.start is None and a.verb in (*_ELEMENT_VERBS, "drag"):
            # Its middle is whatever happens to be drawn there: nothing in it is acted on without a point.
            return Result(FAILED, line, "a surface has no names in it: name a point of it (press #N x y, drag #N x1 y1 x2 y2)")
        if a.start is not None and el is not None and not self.dry_run and snap is not None:
            pointed = pointrules.judge(a, snap, el, self.reader, read=self.read_point, lang=lang_code)
            if pointed.failure:
                return Result(FAILED, line, pointed.failure)
            judged = pointed.snapshot
        if pointed is None and a.verb == "key" and not self.dry_run:
            judged = self._with_the_focus(a, judged)
        risk = pointed.risk if pointed is not None else classify(a, judged)
        if risk is None and is_erase(a) and judged:
            if not any(e.focused and e.handle is not None for e in judged.elements):
                risk = classify(a, None)
        if risk is None and a.verb in ("type", "paste") and el is None and not self.dry_run and self._secure():
            risk = Risk("credentials", "")           # the system says a password field has the keyboard
        fingerprint = None
        if risk is not None:
            if self.dry_run:
                return Result(DRY, line, f"would ask: {risk_question(risk, lang_code)}", risk=risk.kind)
            fingerprint = action_fingerprint(a, judged, risk)
            self.consent.clear()
            if not self._ask(risk, lang_code):
                self.consent.clear()
                return Result(REFUSED, line, "not confirmed", risk=risk.kind)
            self.consent.grant(fingerprint, risk.kind)
            if self.stop.is_set():
                self.consent.clear()
                return Result(STOPPED, line)
            if not self._front_same(snap):
                self.consent.clear()
                return Result(STALE, line, "the destination changed during confirmation")
            # The yes is worth exactly the action that was put in words and nothing else.
            if not self.consent.consume(action_fingerprint(a, judged, risk), risk.kind):
                self.consent.clear()
                return Result(STALE, line, "the action changed after it was confirmed", risk=risk.kind)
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
                destination = judged if a.verb == "key" else snap
                changed = self._verify_dispatch(a, destination, risk)
                if changed is not None:
                    return changed

                reason = self._point_change_reason(a, snap, pointed, lang_code) if pointed is not None else None
                if reason is not None:
                    return Result(STALE, line, reason)
                if risk and action_fingerprint(a, judged, risk) != fingerprint:
                    return Result(STALE, line, "the confirmed action changed before dispatch")
                if self.stop.is_set():
                    return Result(STOPPED, line)

                return getattr(self, "_do_" + a.verb)(a, el, destination, risk)
        except Exception as e:  # noqa: BLE001  one failing action must not kill the session
            return Result(FAILED, line, f"{type(e).__name__}: {e}")

    @staticmethod
    def _secure() -> bool:
        from . import secure
        return bool(secure.secure_input_active())

    def _control_attributes(self, element: Element) -> dict[str, object]:
        if element.in_web and element.offscreen:
            return self._live_attrs(element.handle, ["AXRole", "AXEnabled", "AXReadOnly", "AXEditable", "AXFocused"])

        return self._live_attrs(element.handle)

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
        try:
            raw = self.reader.ax.attrs(handle, names or _AX_LIVE_ATTRS)
            return raw if isinstance(raw, dict) else {}
        except Exception:  # noqa: BLE001  an unreadable element is treated as changed
            return {}

    def _live_child_text(self, handle, depth: int = 0) -> str | None:
        """The child-derived label read live, for rows and buttons named by their content."""
        if depth > 2:
            return None
        try:
            raw = self.reader.ax.attrs(handle, ["AXChildren"])
        except Exception:  # noqa: BLE001
            return None
        children = raw.get("AXChildren") if isinstance(raw, dict) else None
        if not isinstance(children, (list, tuple)) or not children:
            return None
        parts: list[str] = []
        for child in children:
            if isinstance(child, dict):
                cur = child
            else:
                try:
                    cur = self.reader.ax.attrs(child, ["AXRole", "AXValue", "AXTitle", "AXDescription"])
                except Exception:  # noqa: BLE001
                    continue
                if not isinstance(cur, dict):
                    continue
            # the same texts the reader builds such a label from (runtime/axtree.py: _descendant_text)
            v = plain(cur.get("AXValue")) if cur.get("AXRole") in ("AXStaticText", "AXTextField") and isinstance(cur.get("AXValue"), str) else ""
            v = v or plain(cur.get("AXTitle")) or plain(cur.get("AXDescription"))
            if v and v not in parts:
                parts.append(v[:60])
            elif not v and not isinstance(child, dict):
                nested = self._live_child_text(child, depth + 1)
                for piece in (nested or "").split(" | "):
                    if piece and piece not in parts:
                        parts.append(piece)
            if len(parts) >= 4:
                break
        return " | ".join(parts) if parts else None

    def _still_same(self, el, raw=None) -> bool:
        if el.handle is None:
            return False
        if el.in_web and el.offscreen:
            # Out of view in a page: its name is not asked for (runtime/axtree.py: NAMING, a
            # browser can crash on it). That it is still there, with the same role, is enough.
            return self.reader.ax.attr(el.handle, "AXRole") == el.role
        if raw is None:
            raw = self._control_attributes(el)
        if not raw or raw.get("AXRole") != el.role:
            return False
        if el.kind == surface.SURFACE_KIND:
            return True                    # its label is its size, given here (runtime/surface.py): the role is what it is
        if el.kind in ("menu", "menuitem"):
            if T.clean(raw.get("AXTitle")) != el.label.rsplit(" > ", 1)[-1]:
                return False
            return el.marked == bool(str(raw.get("AXMenuItemMarkChar") or "").strip())
        if el.child_derived:
            # The label was put together from the texts inside (a row of files: name, date, size).
            # Read again it need not come out letter for letter the same (a clock that moved on, a
            # piece more or less), so what is asked is that the thing is still the same one: its
            # first text, which is its name, is still in there.
            child = self._live_child_text(el.handle)
            if child is None:
                return False
            first = T.clean(el.label.split(" | ", 1)[0])[:60]
            return bool(first) and first in [T.clean(piece) for piece in child.split(" | ")]
        now = [T.clean(raw.get(k))[:80] for k in ("AXTitle", "AXDescription", "AXPlaceholderValue", "AXHelp")]
        now = [v for v in now if v]
        if el.label:
            return el.label in now
        return True if el.role in TEXT_ROLES else not raw or raw.get("AXRole") == el.role

    def _point_change_reason(self, action: Action, snapshot: Snapshot, previous: pointrules.Judged, lang: str) -> str | None:
        """Why the point may no longer be acted on, or None when what is there is unchanged."""
        current = pointrules.judge(action, snapshot, snapshot.get(action.target), self.reader,
                                   read=self.read_point, lang=lang)
        if current.failure:
            return current.failure
        if current.found == previous.found and current.risk == previous.risk:
            return None

        return "what is at the point changed before dispatch"

    def _drawn_label(self, snapshot: Snapshot, target: Element) -> str:
        if not target.frame:
            return ""

        point = pointwords.under(self.reader, snapshot.app.get("pid"), *grip(target))

        return point.words if point.inside and point.readable else ""

    def _verify_dispatch(self, action: Action, snapshot: Snapshot | None, risk: Risk | None) -> Result | None:
        line = action.line()
        if self.stop.is_set():
            return Result(STOPPED, line)
        if not self._front_same(snapshot):
            return Result(STALE, line, "the destination changed before dispatch")

        if action.target is None and action.verb in ("key", "type", "paste", "select", "copy", "select_text"):
            changed = self._verify_active_focus(snapshot, line)
            if changed is not None:
                return changed
        if action.verb in _ELEMENT_VERBS and snapshot is not None:
            changed = self._verify_endpoints(action, snapshot, risk)
            if changed is not None:
                return changed

        destructive = risk is not None and risk.kind == "delete" and is_erase(action)
        if risk is not None and not self._same_selection(snapshot, destructive):
            return Result(STALE, line, "the selection could not be verified after confirmation")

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
        if not self._still_same(el):
            return Result(STALE, line, "the element changed during the action")
        raw = self._control_attributes(el)
        if not reports_enabled(raw.get("AXEnabled")):
            return Result(FAILED, line, "element is disabled")
        if require_focus and (snap.binding or "AXFocused" in raw) and not self._still_focused(el, snap, raw):
            return Result(STALE, line, "the target lost keyboard focus")
        sub = str(raw.get("AXSubrole") or "")
        secure_roles = set(safety_rules().get("secure_subroles") or [])
        if sub and sub in secure_roles and not el.secure:
            return Result(STALE, line, "the target became a secure field")
        if el.secure and (el.subrole in secure_roles or sub) and sub not in secure_roles:
            return Result(STALE, line, "the target is no longer a secure field")
        return None

    def _verify_active_focus(self, snap: Snapshot | None, line: str) -> Result | None:
        """Check the focused control of a targetless action is still the live focused one."""
        if self.stop.is_set():
            return Result(STOPPED, line)
        if snap is None:
            return None
        if not self._front_same(snap):
            return Result(STALE, line, "the front app changed since the screen was read")
        el = next((e for e in snap.elements if e.focused), None)
        if el is None or el.seen or el.handle is None:
            return None
        if not self._still_same(el):
            return Result(STALE, line, "the focused element changed")
        raw = self._control_attributes(el)
        if not self._still_focused(el, snap, raw):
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

    def _still_focused(self, el, snap: Snapshot | None, raw: dict) -> bool:
        """Whether the keyboard is still in this control: its own attribute when it reports focus,
        else the system's focused element for the app, which must be the same one. A control whose
        focus is neither affirmed nor matched is treated as no longer focused."""
        if _reports_focused(raw.get("AXFocused")):
            return True
        pid = (snap.app or {}).get("pid") if snap is not None else None
        if not pid:
            return False
        try:
            live = self.reader.ax.attr_raw(self.reader.ax.app_element(int(pid)), "AXFocusedUIElement")
        except Exception:  # noqa: BLE001  an unreadable focus cannot be presumed still there
            return False
        return live == el.handle

    def _hit_verifies(self, el, x: float, y: float, snap: Snapshot | None) -> bool:
        """A hit-test agrees with the snapshot element at (x, y), for an explicit unsupported AX action."""
        if snap is None or not snap.app.get("pid"):
            return False
        ax = getattr(self.reader, "ax", None)
        fn = getattr(ax, "element_at", None) or getattr(self.reader, "element_at", None)
        if not callable(fn):
            return False
        try:
            hit = fn(int(snap.app["pid"]), x, y)
        except Exception:  # noqa: BLE001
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
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        background = self._opens_in_background()
        pinned = command_target.current()
        if background and pinned is not None and pinned.path == path and pinned.is_alive(self.reader):
            # The app this command works in, already open with its window, behind the user's:
            # there is nothing to open, and asking the system again can bring it forward.
            self.last_opened = path
            return Result(DONE, a.line(), f"{path.rsplit('/', 1)[-1][:-4]} (already open)")
        argv = ["/usr/bin/open", "-g", "-a", path] if background else ["/usr/bin/open", "-a", path]
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return Result(FAILED, a.line(), (r.stderr or "").strip())
        name = path.rsplit("/", 1)[-1][:-4]
        if apps.is_browser(path):
            self.browser = path
        self.last_opened = path
        if background:
            if not getattr(self._ctx, "wait", True):
                return Result(DONE, a.line(), f"{name} ({how})")
            if self._wait_window(path, 8.0):                # in the background, with a window
                return Result(DONE, a.line(), f"{name} ({how})")
            return Result(FAILED, a.line(), f"{name} did not show a window")
        if not getattr(self._ctx, "wait", True):
            return Result(DONE, a.line(), f"{name} ({how})")
        if self.wait_front(path, 8.0):                      # in front, with a window
            self.reader.pump(0.25)
            return Result(DONE, a.line(), f"{name} ({how})")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        return Result(FAILED, a.line(), f"{name} did not come to the front")   # timeout, not cancellation

    def _wait_window(self, path: str, timeout: float = 8.0) -> bool:
        """Wait for an app opened in the background to show a window, without bringing it front."""
        deadline = time.monotonic() + timeout
        while not self.stop.is_set() and time.monotonic() < deadline:
            record = command_target.running_app(self.reader, path)
            if record and record.get("pid"):
                window, _ = command_target.window_of(self.reader, int(record["pid"]))
                if window is not None:
                    return True
            self.reader.pump(0.05)
        return False

    def _bring_front(self, path: str) -> None:
        """Ask again for an app to come to the front. macOS lets the app that is active decide
        whether a launch may take the screen from it, and sometimes it does not (measured: three
        of fifty launches stayed behind the terminal or the browser). An accessibility client
        may set the front app itself."""
        try:
            from AppKit import NSWorkspace
            for app in NSWorkspace.sharedWorkspace().runningApplications():
                if app.bundleURL() is not None and str(app.bundleURL().path()) == path:
                    app.activateWithOptions_(1 << 0)        # all of its windows
                    self.reader.ax.set_attr(self.reader.ax.app_element(int(app.processIdentifier())), "AXFrontmost", True)
                    return
        except Exception:  # noqa: BLE001  asking again is a courtesy: the wait decides
            pass

    def wait_front(self, path: str, timeout: float = 4.0) -> bool:
        """Block (main thread) until the app at `path` is the front app."""
        pinned = command_target.current()
        if pinned is not None and command_target.same_app_path(pinned.path, path):
            # It is the command's target and it was deliberately opened without taking the screen:
            # what is waited for is its window, not the keyboard.
            return pinned.is_alive(self.reader)
        name = path.rsplit("/", 1)[-1][:-4]
        start = time.monotonic()
        nudges = [0.7, 2.5, 5.0]                           # when to ask again, if it is still behind
        while time.monotonic() - start < timeout and not self.stop.is_set():
            f = self.reader.front()
            if f and (f.get("path") == path or f.get("name") == name):
                return True
            if nudges and time.monotonic() - start >= nudges[0]:
                nudges.pop(0)
                self._bring_front(path)
            self.reader.pump(0.04)
        return False

    def _do_open_url(self, a, el, snap, risk) -> Result:
        """Go to a page in the browser, in the tab that is already open. A new window is made
        only when the browser has none."""
        url = (a.text or "").strip()
        if not url.lower().startswith(("https://", "http://")):
            return Result(FAILED, a.line(), "only http(s) URLs are opened")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        from .fast import config, default_browser
        browser = self.browser or default_browser()
        background = self._opens_in_background()
        if browser:
            self.browser = browser
            if browser == self.last_opened:                      # this command just launched it
                self._wait_launched(browser)
                if self.stop.is_set():
                    return Result(STOPPED, a.line())
            if background and self._target_is_browser(browser) and self._window_navigation_supported():
                return self._open_in_background(a, browser, url)
            if not background:
                how = self._navigate(browser, url)
                if how:
                    self.last_opened = browser
                    return Result(DONE, a.line(), how)
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if background:
            return self._open_page_without_the_front(a, browser, url)
        argv = ["/usr/bin/open", "-a", browser, url] if browser else ["/usr/bin/open", url]
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        r = subprocess.run(argv, capture_output=True, text=True, timeout=30)
        self.last_opened = browser or self.last_opened
        # The browser did not take the address in its open tab (no scripting for it, or the
        # user has not allowed this app to control it): it is said, never hidden.
        return Result(DONE if r.returncode == 0 else FAILED, a.line(), (r.stderr or "").strip() or "new tab", fallback="new tab")

    def _target_is_browser(self, browser_path: str) -> bool:
        """Whether the pinned target is the browser the page is asked for."""
        pinned = command_target.current()
        return pinned is not None and command_target.same_app_path(pinned.path, browser_path)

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
        detail = (r.stderr or "").strip() or "opened without the front"

        return Result(DONE if r.returncode == 0 else FAILED, action.line(), detail)

    def _navigate(self, browser_path: str, url: str) -> str | None:
        """Ask the browser to load `url` in its current tab. None when that could not be done
        (no scripting for this browser, or the user has not allowed it yet)."""
        kind = _browser_scripting_kind(browser_path)
        if kind is None:
            return None
        q = '"' + url.replace("\\", "\\\\").replace('"', '\\"') + '"'
        app = '"' + browser_path.rsplit("/", 1)[-1][:-4] + '"'
        if kind == "safari":
            script = (f"tell application {app}\n if (count of windows) = 0 then\n make new document with properties {{URL:{q}}}\n"
                      f" else\n set URL of front document to {q}\n end if\n activate\nend tell")
        else:
            script = (f"tell application {app}\n if (count of windows) = 0 then\n make new window\n end if\n"
                      f" set URL of active tab of front window to {q}\n activate\nend tell")
        try:
            r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return "same tab" if r.returncode == 0 else None

    def _open_in_background(self, action: Action, browser: str, url: str) -> Result:
        pinned = command_target.current()
        failure = Result(FAILED, action.line(), "the page could not be opened in its window")
        if pinned is None or not command_target.same_app_path(pinned.path, browser):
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
        if pinned is not command_target.current():
            return failure
        if not pinned.is_alive(self.reader):
            command_target.mark_closed()
            return Result(FAILED, action.line(), command_target.WINDOW_CLOSED)
        if self.stop.is_set():
            return Result(STOPPED, action.line())

        return Result(DONE, action.line(), navigation) if navigation else failure

    def _wait_for_background_load(self, pinned: command_target.Target, timeout_in_seconds: float = 3.0) -> None:
        """Wait through Chromium redirects, but give the front back as soon as it is taken."""
        if self._scripting_kind(pinned.path) != "chromium":
            return

        deadline = time.monotonic() + timeout_in_seconds
        while time.monotonic() < deadline and not self.stop.is_set():
            self.reader.pump(0.15)
            if self.stop.is_set() or pinned is not command_target.current() or not pinned.is_alive(self.reader):
                break
            if handback.target_in_front(self.reader, pinned.pid):
                break
            application = self.reader.ax.app_element(pinned.pid)
            if self.reader.ax.attr_raw(application, "AXFocusedWindow") != pinned.window:
                break
            if not self._chromium_loading(pinned):
                break

    def _chromium_loading(self, pinned: command_target.Target) -> bool:
        """Whether the pinned Chromium window's tab is still loading."""
        app = '"' + pinned.path.rsplit("/", 1)[-1][:-4] + '"'
        script = f"tell application {app} to get loading of active tab of front window"
        try:
            r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            return False

        return r.returncode == 0 and (r.stdout or "").strip() == "true"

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
        frame = vision.window_numbered(pinned.window_number) if pinned.window_number is not None else None
        if not frame:
            frame = command_target.frame_of(self.reader, pinned.window)   # most apps give their windows no number
        if kind is None or not frame:
            return None
        try:
            title = str(self.reader.ax.attr_raw(pinned.window, "AXTitle") or "")
        except Exception:  # noqa: BLE001
            title = ""
        script = window_script(pinned.path.rsplit("/", 1)[-1][:-4], kind, frame, title, url)
        if pinned is not command_target.current() or not pinned.is_alive(self.reader):
            return None
        if self.stop.is_set() or not command_target.is_in_background():
            return None
        try:
            r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return "same tab" if r.returncode == 0 and (r.stdout or "").strip() == "ok" else None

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
        """Show a folder in Finder. Folders only: opening a file could run it."""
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
        return Result(DONE if r.returncode == 0 else FAILED, a.line(), (r.stderr or "").strip())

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
            done = keys.glide_to(f[0] + f[2] / 2, f[1] + f[3] / 2, int(cfg.get("ms", 180)),
                                 should_stop=self.stop.is_set)
            return bool(done) and not self.stop.is_set()
        return not self.stop.is_set()

    def _do_copy_page(self, a, el, snap, risk) -> Result:
        """The whole text of the page or document in front, onto the clipboard: read on this Mac
        and never sent anywhere, so it is exact, quick and private."""
        from . import pagetext
        got = pagetext.read(self.reader, max_chars=60000)
        text = self._plain(got.get("text") or "")
        if not text:
            return Result(FAILED, a.line(), "nothing could be read here")
        if not clipboard.set(text):
            return Result(FAILED, a.line(), "could not write to the clipboard")
        return Result(DONE, a.line(), f"{len(text)} characters of the page")

    @staticmethod
    def _plain(text: str) -> str:
        """A page's text as a person would paste it: without the marks the reader adds for a
        brain (links in [brackets], headings behind #, bullets, footnote numbers on their own)."""
        import re
        lines = []
        for line in text.split("\n"):
            if re.fullmatch(r"\s*(\[\[?\d+\]?\]\s*)+", line) or line.strip() in ("[editar]", "[edit]"):
                continue                               # a footnote mark or an edit link on its own line
            line = re.sub(r"^#{1,6}\s+", "", line)
            line = re.sub(r"\[\[?(\d+)\]?\]", "", line)
            line = re.sub(r"\[([^\[\]\n]+)\]", r"\1", line)
            line = re.sub(r"\s+([,.;:)])", r"\1", line)
            lines.append(re.sub(r"[ \t]{2,}", " ", line).rstrip())
        return "\n".join(lines).strip()

    def _do_point(self, a, el, snap, risk) -> Result:
        """A click on a point inside an element: once for press, twice for open, the secondary
        button for menu."""
        x, y = surface.point_inside(el.frame, a.start)
        allowed = self._pointer_allowed(a.line())
        if allowed is not None:
            return allowed
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if not self._front_same(snap):
            return Result(STALE, a.line(), "the window or tab changed before the click")
        # No glide and no pause after: the click itself takes the pointer there, and what comes
        # next reads the screen. Of the 180 ms from the planner's line to the click, these were 100.
        keys.click(x, y, count=2 if a.verb == "open" else 1, button="right" if a.verb == "menu" else "left", settle_s=0.0)
        return Result(DONE, a.line(), "clicked on the point", fallback="pixel", risk=risk.kind if risk else None)

    def _do_open(self, a, el, snap, risk) -> Result:
        """What a double click does: open a file or a folder, play a song, enter an item. Rows and
        cells of a list are double-clicked; anything else is pressed."""
        if a.start is not None:
            return self._do_point(a, el, snap, risk)
        if el.kind not in ("row", "cell") or el.in_web or not (el.frame and el.frame[2] > 0 and el.frame[3] > 0):
            return self._do_press(a, el, snap, risk)
        self._point_at(el, snap)
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        allowed = self._pointer_allowed(a.line())
        if allowed is not None:
            return allowed
        changed = self._verify_target(el, snap, a.line())
        if changed is not None:
            return changed
        keys.click(*self._grip(el), count=2)
        return Result(DONE, a.line(), "opened", risk=risk.kind if risk else None)

    def _do_press(self, a, el, snap, risk) -> Result:
        if a.start is not None:
            return self._do_point(a, el, snap, risk)
        if not self._point_at(el, snap):                # stopped before or while the pointer was on its way
            return Result(STOPPED, a.line())
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        changed = self._verify_target(el, snap, a.line())
        if changed is not None:
            return changed
        if risk is not None and not self._same_selection(snap):
            return Result(STALE, a.line(), "the selection changed before the press")
        if not el.seen and el.role in ("AXRow", "AXCell") and not el.in_web:
            # A row of a native list: pressing it selects it (in Finder, AXPress would open the
            # file). Opening is `open #N`.
            if self._select_row(el):
                return Result(DONE, a.line(), "selected", risk=risk.kind if risk else None)
        if el.seen:
            # Found by reading the pixels (runtime/vision.py): it has a place, not a handle.
            if not (el.frame and el.frame[2] > 0 and el.frame[3] > 0):
                return Result(FAILED, a.line(), "the element read from the screen has no place")
            if self.stop.is_set():
                return Result(STOPPED, a.line())
            allowed = self._pointer_allowed(a.line())
            if allowed is not None:
                return allowed
            keys.click(el.frame[0] + el.frame[2] / 2, el.frame[1] + el.frame[3] / 2)
            return Result(DONE, a.line(), "seen on the screen", fallback="pixel", risk=risk.kind if risk else None)
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        AS = self.reader.ax.AS
        err = AS.AXUIElementPerformAction(el.handle, "AXPress")
        err = err[0] if isinstance(err, tuple) else err
        if err == 0:
            return Result(DONE, a.line(), risk=risk.kind if risk else None)
        if err == AX_CANNOT_COMPLETE:
            # The app did not answer in time, which is what a press that opens a sheet or starts a
            # navigation looks like. Pressing again, or clicking, could do it twice.
            return Result(DONE, a.line(), "sent; the app did not answer in time", risk=risk.kind if risk else None)
        if err == AX_INVALID_ELEMENT:
            return Result(STALE, a.line(), "the element is gone")
        if err == AX_ACTION_UNSUPPORTED and el.role in ("AXRow", "AXCell"):
            if self.reader.ax.set_attr(el.handle, "AXSelected", True) == 0:
                return Result(DONE, a.line(), "selected")
        if err == AX_ACTION_UNSUPPORTED and el.frame and el.frame[2] > 0 and el.frame[3] > 0:
            # Only an explicitly unsupported AX action may fall back to a click, and only when a
            # hit-test at that point still names this very element.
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
                self._click_verified(x, y)
                return Result(DONE, a.line(), "unsupported AX action; verified at its place", fallback="pixel")
        return Result(FAILED, a.line(), f"AXPress failed ({err}); the element was not touched at a guess")

    @staticmethod
    def _click_verified(x: float, y: float) -> None:
        keys.click(x, y)

    def _focus(self, a, el, snap, risk, check_secure: bool = True) -> tuple[str | None, Result | None]:
        """Put the keyboard focus on `el` the way `type` does.

        Returns (fallback, a result to give back); the result is None when the focus is there.
        With check_secure the system is asked whether a password field now has the keys, which
        is how one the snapshot did not mark as secure is still caught.
        """
        fallback = None
        if not self._point_at(el, snap):
            return fallback, Result(STOPPED, a.line(), "stopped while moving to the target")
        changed = self._verify_target(el, snap, a.line())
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
            keys.click(el.frame[0] + el.frame[2] / 2, el.frame[1] + el.frame[3] / 2)
            fallback = "pixel"
        elif not ok:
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
            effective = Risk("credentials", el.label or el.kind)
            self.consent.clear()
            fingerprint = action_fingerprint(a, snap, effective)
            if not self._ask(effective, lang):
                self.consent.clear()
                return fallback, Result(REFUSED, a.line(), "not confirmed", risk="credentials")
            self.consent.grant(fingerprint, effective.kind)
            if self.stop.is_set():
                self.consent.clear()
                return fallback, Result(STOPPED, a.line())
            changed = self._verify_target(el, snap, a.line(), require_focus=True)
            if changed is not None:
                self.consent.clear()
                return fallback, changed
            if not self.consent.consume(action_fingerprint(a, snap, effective), effective.kind):
                self.consent.clear()
                return fallback, Result(STALE, a.line(), "the action changed after it was confirmed")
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
        edited = self._edit_in_its_window(a, el, text)
        if edited is not None:
            return edited
        if el is not None and not self.dry_run and el.role in ("AXTextField", "AXSearchField", "AXComboBox") and el.value:
            # A one-line field that already holds something: what is typed takes its place (a
            # file name in a save dialog became "Untitlednegrita.rtf" when it was added to it).
            self._press("cmd+a")
            time.sleep(0.03)
        if el is None and self._secure() and (risk is None or risk.kind != "credentials"):
            # The keyboard may have moved into a password field after typing was confirmed.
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
        return Result(DONE, a.line(), fallback=fallback, risk=risk.kind if risk else None)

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
        try:
            self._press(combo)
        except keys.KeyError_ as e:
            return Result(FAILED, a.line(), str(e))
        return Result(DONE, a.line(), risk=risk.kind if risk else None)

    def _do_copy(self, a, el, snap, risk) -> Result:
        """Put text on the clipboard: the label of #N, a quoted text, or, for plain `copy`, what
        the app copies with the system shortcut. That last one is read back, because the caller
        needs to tell the brain what is now on the clipboard."""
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
                try:
                    chosen = self.reader.ax.attr_raw(field, "AXSelectedText")
                except Exception:  # noqa: BLE001
                    chosen = None
                if isinstance(chosen, str) and chosen:
                    return self._put(a.line(), str(chosen))
        before = clipboard.get()
        r = self._send_shortcut(a, risk)
        if r.status != DONE:
            return r
        now = self._clipboard_after(before)
        if self.stop.is_set():
            return Result(STOPPED, a.line())        # the user took the Mac back while it waited
        if now is None:
            return Result(FAILED, a.line(), "nothing was selected", risk=risk.kind if risk else None)
        return Result(DONE, a.line(), now[:COPY_DETAIL_CHARS], risk=risk.kind if risk else None)

    @staticmethod
    def _put(line: str, text: str) -> Result:
        if not clipboard.set(text):
            return Result(FAILED, line, "could not write to the clipboard")
        return Result(DONE, line, text[:COPY_DETAIL_CHARS])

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

    @staticmethod
    def _focused_element(snapshot: Snapshot | None) -> Element | None:
        if snapshot is None:
            return None

        return next((candidate for candidate in snapshot.elements if candidate.focused), None)

    def _verify_input(self, element: Element | None, snapshot: Snapshot | None, line: str) -> Result | None:
        if element is None:
            changed = self._verify_active_focus(snapshot, line)
            if changed is not None:
                return changed

            focused = self._focused_element(snapshot)
            return None if focused is None else self._refuse_text_control(focused, line, is_focused=True)

        changed = self._verify_target(element, snapshot, line, require_focus=True)
        if changed is not None:
            return changed

        return self._refuse_text_control(element, line)

    def _do_paste(self, a, el, snap, risk) -> Result:
        """Paste the clipboard where the keyboard focus is, or into #N after focusing it, with
        the same checks `type` makes: a password field needs the same confirmation."""
        if not clipboard.get():
            return Result(FAILED, a.line(), "the clipboard is empty")
        fallback = None
        if el is not None:
            fallback, refused = self._focus(a, el, snap, risk)
            if refused is not None:
                return refused
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if el is None and self._secure() and (risk is None or risk.kind != "credentials"):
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
        r = self._send_shortcut(a, risk)
        if r.status == DONE:
            r.fallback = fallback
        return r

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
        """The read an Enter is judged on, with the control that has the keyboard added when the
        read does not show one. A menu a page draws is not always in the list, and Enter with
        nothing known to be focused is asked about every time; with the control known, it is judged
        by what that control is and says. A control with no name of its own is not added: the rules
        have nothing to judge, so the read stays as it was and Enter is asked about. Any doubt
        leaves the read as it was."""
        combo = (a.text or "").replace(" ", "").lower()
        if snap is None or combo not in ("enter", "return"):
            return snap
        if any(e.focused for e in snap.elements):
            return snap
        from .axtree import Element, is_secure_subrole, short_kind
        ax = self.reader.ax
        try:
            pid = int((snap.app or {}).get("pid") or 0)
            focus = ax.attr_raw(ax.app_element(pid), "AXFocusedUIElement") if pid else None
            if focus is None:
                return snap
            raw = ax.attrs(focus, ["AXRole", "AXTitle", "AXDescription", "AXSubrole", "AXEnabled"]) or {}
            role = str(raw.get("AXRole") or "")
            sub = str(raw.get("AXSubrole") or "")
            kind = short_kind(role, sub)
            if kind is None:
                return snap
            label = next((str(raw[key]).strip() for key in ("AXTitle", "AXDescription")
                          if isinstance(raw.get(key), str) and str(raw[key]).strip()), "")
            if not label:
                return snap
            in_page = any(ax.attr_raw(above, "AXRole") == "AXWebArea" for above in self._ancestors(focus, 16)[1:])
        except Exception:  # noqa: BLE001
            return snap
        secure = is_secure_subrole(sub)
        number = max((e.id for e in snap.elements), default=0) + 1
        focused = Element(number, role, "securefield" if secure else kind, label, subrole=sub,
                          secure=secure, handle=focus, focused=True, in_web=in_page,
                          enabled=reports_enabled(raw.get("AXEnabled")))
        return replace(snap, elements=[*snap.elements, focused])

    def _focused_in_target(self):
        """The element that has the keyboard in the window a command is pinned to, None when the
        keyboard is elsewhere (another window of the same app, or another app)."""
        pinned = command_target.current()
        if pinned is None or pinned.window is None:
            return None
        try:
            focus = self.reader.ax.attr_raw(self.reader.ax.app_element(pinned.pid), "AXFocusedUIElement")
        except Exception:  # noqa: BLE001
            return None
        if focus is None or not self._belongs_to_window(focus, pinned.window):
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

    def _background_finder(self) -> command_target.Target | None:
        pinned = command_target.current()
        if pinned is None or not self._opens_in_background():
            return None

        operation = capabilities.BackgroundOperation.EDIT_NAME_FIELD
        if not capabilities.can_work_in_background(pinned.bundle_id, operation):
            return None

        return pinned

    def _lost_editor(self, pinned: command_target.Target, field: object) -> bool:
        if pinned is not command_target.current() or not pinned.is_alive(self.reader):
            return True

        front = command_target.actual_front(self.reader)
        if not front or not front.get("pid") or int(front["pid"]) == pinned.pid:
            return True

        accessibility = self.reader.ax
        application = accessibility.app_element(pinned.pid)
        return (accessibility.attr_raw(application, "AXFocusedWindow") != pinned.window
                or field is None or self._focused_in_target() != field or self.stop.is_set())

    def _expected_editor(self, snap: Snapshot | None) -> object | None:
        """Bind a targetless edit before a prompt or handoff can change focus."""
        focused = [item for item in snap.elements if item.focused] if snap is not None else []
        if not focused:
            return self._focused_in_target()
        return focused[0].handle if len(focused) == 1 and not focused[0].secure else None

    def _edit_in_its_window(self, a: Action, el: Element | None, text: str) -> Result | None:
        pinned = self._background_finder()
        if pinned is None:
            return None

        expected = el.handle if el is not None else self._ctx.expected_editor
        field = self._focused_in_target()
        if self._lost_editor(pinned, field) or expected != field:
            return Result(FAILED, a.line(), "the field is not focused in its window")
        if self._secure() or (el is not None and el.secure):
            return None
        if str(self.reader.ax.attr(field, "AXSubrole") or "") in safety_rules().get("secure_subroles", ()):
            return Result(FAILED, a.line(), "the focused field is secure")
        if not backgroundedit.is_name_field(self.reader.ax, field):
            return None

        attributes = self._live_attrs(field)
        if not reports_enabled(attributes.get("AXEnabled")):
            return Result(FAILED, a.line(), "the focused field is disabled")
        if controlaction.reports_read_only(attributes):
            return Result(FAILED, a.line(), "the focused field is read-only")

        edit = backgroundedit.NameEdit(field, text, lambda: self._secure() or self._lost_editor(pinned, field))
        edited = backgroundedit.replace_name(self.reader.ax, edit)
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if edited is None:
            return Result(FAILED, a.line(), "the field cannot be named in its window")
        if not edited:
            return Result(FAILED, a.line(), "the field did not take the name from its window")

        return Result(DONE, a.line(), "named in its window")

    def _confirm_in_its_window(self, a: Action) -> Result | None:
        combo = (a.text or "").replace(" ", "").lower()
        if combo not in ("enter", "return", "escape", "esc"):
            return None

        pinned = self._background_finder()
        if pinned is None:
            return None

        field = self._focused_in_target()
        if self._lost_editor(pinned, field):
            return Result(FAILED, a.line(), "the field is not focused in its window")
        if self._secure() or not backgroundedit.is_name_field(self.reader.ax, field):
            return None

        cancelling = combo in ("escape", "esc")
        perform = backgroundedit.cancel if cancelling else backgroundedit.confirm
        outcome = "cancelled" if cancelling else "confirmed"
        performed = perform(self.reader.ax, field, lambda: self._secure() or self._lost_editor(pinned, field))
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if not performed:
            return Result(FAILED, a.line(), f"the name was not {outcome} in its window")

        return Result(DONE, a.line(), f"{outcome} in its window")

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

    def _menu_owner(self, chain: list):
        """The element of `chain` an open menu hangs from, waiting a moment for it to appear."""
        from . import axtree
        deadline = time.monotonic() + MENU_WAIT_S
        while True:
            for handle in chain:
                try:
                    if axtree.open_menu(self.reader.ax, handle) is not None:
                        return handle
                except Exception:  # noqa: BLE001
                    continue
            if time.monotonic() >= deadline or self.stop.is_set():
                return None
            time.sleep(MENU_POLL_S)

    def _do_menu(self, a, el, snap, risk) -> Result:
        """Show the element's own menu, the one a secondary click shows. It is asked for through
        accessibility where the element (or, for a row, its list) takes that; otherwise with a
        secondary click at the element, only where a hit-test still names it. The action is done
        when the menu is open and can be read: its items are in the next screen."""
        if a.start is not None:
            return self._do_point(a, el, snap, risk)
        from . import axtree
        if el.seen or el.handle is None:
            return Result(FAILED, a.line(), "an element read from the pixels has no menu that can be read")
        if not self._point_at(el, snap):
            return Result(STOPPED, a.line())
        changed = self._verify_target(el, snap, a.line())
        if changed is not None:
            return changed
        ax, AS = self.reader.ax, self.reader.ax.AS
        chain = self._ancestors(el.handle)
        asked, fallback = None, None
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
            if not (el.frame and el.frame[2] > 0 and el.frame[3] > 0):
                return Result(FAILED, a.line(), "the element has no menu and no place to click")
            x, y = self._grip(el)
            if not self._hit_verifies(el, x, y, snap):
                return Result(FAILED, a.line(), "the element has no menu action and is not what is at its place; nothing was clicked")
            allowed = self._pointer_allowed(a.line())
            if allowed is not None:
                return allowed
            keys.click(x, y, button="right")
            fallback = "pixel"
        owner = self._menu_owner(chain)
        if owner is None:
            if fallback:
                # Something may be open that cannot be read: it is closed, so the next action
                # does not land in a menu nobody sees.
                try:
                    self._press("escape")
                except keys.KeyError_:
                    pass
            return Result(FAILED, a.line(), "no menu that can be read appeared")
        axtree.note_context_menu(owner)
        return Result(DONE, a.line(), "its menu is open", fallback=fallback, risk=risk.kind if risk else None)

    # ---- selecting words inside a text ------------------------------------------------------

    @staticmethod
    def _find_text(value: str, text: str) -> tuple[int, int]:
        """Where `text` is in `value`: (start, length) in characters, (-1, 0) when it is not.
        Exact first; then without regard to case; then with any run of spaces between words."""
        at = value.find(text)
        if at >= 0:
            return at, len(text)
        low, want = value.lower(), text.lower()
        if len(low) == len(value) and len(want) == len(text):
            at = low.find(want)
            if at >= 0:
                return at, len(text)
        import re
        words = [re.escape(w) for w in text.split()]
        if words:
            m = re.search(r"\s+".join(words), value, re.I)
            if m:
                return m.start(), m.end() - m.start()
        return -1, 0

    @staticmethod
    def _text_range(location: int, length: int):
        """The value accessibility takes for a range of text."""
        import ApplicationServices as A
        from Foundation import NSRange
        return A.AXValueCreate(A.kAXValueCFRangeType, NSRange(location, length))

    def _focused_handle(self, snap):
        el = next((e for e in snap.elements if e.focused and e.handle is not None and not e.seen), None) if snap is not None else None
        if el is not None:
            return el.handle, el.secure
        pid = (snap.app or {}).get("pid") if snap is not None else None
        if not pid:
            return None, False
        try:
            return self.reader.ax.attr_raw(self.reader.ax.app_element(int(pid)), "AXFocusedUIElement"), False
        except Exception:  # noqa: BLE001
            return None, False

    def _do_select_text(self, a, el, snap, risk) -> Result:
        """Select exactly these words in a text: the field or document that has the keyboard, or
        #N. Done through accessibility (no pointer, no keys), and checked: the action is done
        only when the selection reads back as those words. What a secure field holds is never
        read."""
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
            handle, secure = self._focused_handle(snap)
            if handle is None:
                return Result(FAILED, a.line(), "no text has the keyboard")
            if secure:
                return Result(FAILED, a.line(), "what a secure field holds is never read")
        sub = str(ax.attr(handle, "AXSubrole") or "")
        if sub in set(safety_rules().get("secure_subroles") or []) or self._secure():
            return Result(FAILED, a.line(), "what a secure field holds is never read")
        # What was typed a moment ago may still be on its way into the document: the keys are
        # posted and the app takes them when it can. So the words are looked for more than once.
        deadline = time.monotonic() + TEXT_ARRIVES_S
        while True:
            value = ax.attr(handle, "AXValue")
            if not isinstance(value, str):
                return Result(FAILED, a.line(), "this element has no text that can be selected")
            at, n = self._find_text(value, a.text or "")
            if at >= 0 or time.monotonic() >= deadline or self.stop.is_set():
                break
            time.sleep(0.05)
        if at < 0:
            return Result(FAILED, a.line(), "that text is not in it")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        # Accessibility counts in UTF-16 units; Python in characters.
        location = len(value[:at].encode("utf-16-le")) // 2
        length = len(value[at:at + n].encode("utf-16-le")) // 2
        if ax.set_attr(handle, "AXSelectedTextRange", self._text_range(location, length)) != 0:
            return Result(FAILED, a.line(), "this text does not let a part of it be selected")
        now = ax.attr(handle, "AXSelectedText")
        if not isinstance(now, str) or " ".join(now.split()) != " ".join(value[at:at + n].split()):
            return Result(FAILED, a.line(), "the selection did not take")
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
        window = windows.front_window()
        if window is None:
            return Result(FAILED, a.line(), "there is no window in front to put anywhere")
        before = windows.frame(window)
        visible = windows.visible_frame(window)
        if before is None or visible is None:
            return Result(FAILED, a.line(), "the window or its screen could not be read")
        wanted = place(a.text or "", visible, (before[2], before[3]))
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if not windows.move(window, wanted, before):
            return Result(FAILED, a.line(), "the window did not accept the move or the size")
        now = windows.frame(window)
        if _arrived(now, wanted.as_frame()):
            return Result(DONE, a.line(), risk=risk.kind if risk else None)
        _restore(window, windows, before)
        left = windows.frame(window)
        if _arrived(left, before):
            return Result(FAILED, a.line(), "the system clamped the window: it is put back where it was")
        return Result(FAILED, a.line(), f"the system clamped the window: it is left at {_frame_text(left)}")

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
        combo = (a.text or "").replace(" ", "").lower()
        if not self.dry_run and combo in PLAYER_CONTROLS:
            return self._do_player_key(a, snap, risk, combo)
        if snap is not None and getattr(snap, "dialog", "") and combo in (axtree_rules().get("not_while_dialog") or []):
            # Saving again while the save dialog is open left TextEdit waiting for itself, for ever.
            return Result(FAILED, a.line(), "a dialog is open in this window: it has to be answered or closed first")
        confirmed = self._confirm_in_its_window(a)
        if confirmed is not None:
            return confirmed
        allowed = self._hardware_input_allowed(a.line())
        if allowed is not None:
            return allowed
        changed = self._verify_active_focus(snap, a.line())
        if changed is not None:
            return changed
        if risk is not None and not self._same_selection(snap, is_erase(a) and risk.kind == "delete"):
            return Result(STALE, a.line(), "the selection changed before the key")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        try:
            self._press(a.text or "")
        except keys.KeyError_ as e:
            return Result(FAILED, a.line(), str(e))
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
        move = self.scroller.edge if direction in ("top", "bottom") else self.scroller.page
        if move(direction, should_stop=self.stop.is_set) is False:
            return Result(STOPPED, a.line(), "stopped while scrolling")
        if self.stop.is_set():
            return Result(STOPPED, a.line())
        return Result(DONE, a.line())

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
        if not area or area[2] <= 0 or area[3] <= 0:
            return
        web = [e.frame for e in snap.elements if e.in_web and not e.offscreen and e.frame and e.frame[2] > 0 and e.frame[3] > 0]
        top = min((f[1] for f in web), default=area[1] + min(120.0, area[3] / 4))
        top = min(max(top, area[1]), area[1] + area[3] * 0.6)
        zone = [area[0], top, area[2], area[1] + area[3] - top]             # the window, below its toolbars
        x, y = keys.pointer_position()
        if zone[0] + 8 <= x <= zone[0] + zone[2] - 8 and zone[1] + 8 <= y <= zone[1] + zone[3] - 8:
            return                                                        # already over it
        keys.glide_to(zone[0] + zone[2] / 2, zone[1] + zone[3] / 2, 120, should_stop=self.stop.is_set)

    def _do_confirm(self, a, el, snap, risk) -> Result:      # reached only without a risk (never)
        return Result(NOOP, a.line())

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
            points = surface.points_inside(el.frame, a.start, a.end)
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

        if snap.app.get("bundle_id") == "com.apple.finder" and self._needs_file_guard(el, risk):
            screen = getattr(self.reader.ax, "element_at", None)
            guard = FinderGuard(self.reader.ax if screen else FinderScreen(self.reader.ax), snap.app.get("pid"))
            if b is None or not guard.matches(el, b):
                return Result(STALE, a.line(), "the Finder source or destination could not be verified")

        if self.stop.is_set():
            return Result(STOPPED, a.line())
        if keys.drag(x1, y1, x2, y2, should_stop=self.stop.is_set) is False:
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
