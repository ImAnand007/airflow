from __future__ import annotations

import subprocess
import threading
from dataclasses import replace
from functools import cache

from . import lang
from .actions import Action
from .axtree import Element, Snapshot, safety_rules
from .consent import Approval as Approval
from .consent import Consent as Consent
from .consent import Risk, selected_rows
from .consent import action_fingerprint as action_fingerprint
from .consent import deletion_state_matches as deletion_state_matches
from .droprisk import drop_risk
from .risklabels import is_protected, is_terminal, label_risk, mask_command, matches

_EDIT_ROLES = {"AXTextField", "AXTextArea", "AXSearchField"}
_EDIT_KINDS = {"textfield", "textarea", "searchfield"}
_ENTER_CONTROLS = {"button", "link", "menu", "menubutton", "popup"}
_ERASE_KEYS = {"delete", "forwarddelete"}
_KEY_ALIASES = {
    "command": "cmd", "option": "alt", "opt": "alt", "control": "ctrl", "return": "enter",
    "backspace": "delete", "del": "delete",
}
_MODIFIER_NAMES = {"cmd", "shift", "alt", "ctrl"}
_MAX_SELECTED_NAMES = 3


def _normalized_keys(combo: str) -> str:
    """Fold a combo to its modifiers and its key, wherever the key was written."""
    parts = [part for part in combo.lower().replace(" ", "").split("+") if part]
    if not parts:
        return ""

    names = [_KEY_ALIASES.get(part, part) for part in parts]
    key_index = max((index for index, name in enumerate(names) if name not in _MODIFIER_NAMES),
                    default=len(names) - 1)
    key = names[key_index]
    others = sorted({name for index, name in enumerate(names) if index != key_index})

    return "+".join(others + [key])


def is_erase(action: Action) -> bool:
    """Recognize deletion keys including aliases and modified shortcuts."""
    return action.verb == "key" and _normalized_keys(action.text or "").rsplit("+", 1)[-1] in _ERASE_KEYS


@cache
def _shortcuts() -> dict[str, str]:
    return {
        _normalized_keys(combo): kind
        for kind, combos in safety_rules()["risky_keys"].items()
        for combo in combos
    }


def _focused(snapshot: Snapshot | None) -> Element | None:
    if snapshot is None:
        return None

    controls = (element for element in snapshot.elements if element.focused)
    first = next(controls, None)

    return first if next(controls, None) is None else None


def _in_terminal(snapshot: Snapshot | None) -> bool:
    if snapshot is None:
        return False
    bundle = str(snapshot.app.get("bundle_id") or "").casefold()
    if bundle in {name.casefold() for name in safety_rules()["terminal_bundles"]}:
        return True

    focused = _focused(snapshot)
    if focused is None:
        return any(is_terminal(element) for element in snapshot.elements if element.focused or _can_edit(element))

    return is_terminal(focused)


def _in_form(element: Element) -> bool:
    return "form" in lang.fold(element.region or "").split()


def _can_edit(element: Element) -> bool:
    if not element.enabled or element.offscreen or element.seen:
        return False

    return element.role in _EDIT_ROLES and element.kind in _EDIT_KINDS


def search_focus_safe(snap: Snapshot | None) -> bool:
    """Allow automatic Enter only on a verified search outside a form or checkout."""
    field = _focused(snap)
    if not snap or not field or _in_form(field) or _in_terminal(snap):
        return False
    if (is_protected(field) or label_risk(field.label) or matches("checkout_words", snap.window)
            or snap.app.get("bundle_id") in safety_rules()["messaging_bundles"]):
        return False
    if _can_edit(field):
        return field.role == "AXSearchField" or field.subrole == "AXSearchField" or field.kind == "searchfield" or (
            field.role == "AXTextField" and (lang.fold(field.region) == "search" or matches("search_labels", field.label)))

    return (field.enabled and not field.offscreen and not field.seen
            and field.role == "AXComboBox" and field.subrole == "AXSearchField"
            and field.kind == "searchfield" and lang.fold(field.region) == "search")


def _erase(combo: str, snapshot: Snapshot | None) -> Risk | None:
    field = _focused(snapshot)
    if field and is_protected(field):
        return Risk("credentials", field.label or field.kind)

    selected = selected_rows(snapshot) if snapshot else []
    if combo in _ERASE_KEYS and field and _can_edit(field) and not selected:
        return None

    names = [row.label for row in selected[:_MAX_SELECTED_NAMES] if row.label]
    if len(selected) > _MAX_SELECTED_NAMES:
        names.append(f"+{len(selected) - _MAX_SELECTED_NAMES}")

    return Risk("delete", ", ".join(names) or combo)


def _press(element: Element | None, snapshot: Snapshot | None) -> Risk | None:
    if element is None or snapshot is None:
        return None

    label = element.label
    if snapshot.app.get("bundle_id") not in safety_rules()["harmless_label_bundles"]:
        kind = label_risk(label)
        if kind:
            return Risk(kind, label, ask="account" if kind == "credentials" else "")

    if matches("commit_labels", label):
        if matches("checkout_words", snapshot.window) or (element.in_web and not snapshot.window.strip()):
            return Risk("pay", label)

    if element.kind != "menu" and is_terminal(element):
        return Risk("terminal", label)
    if is_protected(element) and not _can_edit(element):
        return Risk("credentials", label or element.kind, ask="credential_press")

    return None


def _enter(snapshot: Snapshot | None) -> Risk | None:
    if snapshot is None:
        return Risk("send", "")

    focused = _focused(snapshot)
    application = snapshot.app.get("name", "")
    if focused and is_protected(focused):
        return Risk("credentials", focused.label or focused.kind)
    if any(element.in_web for element in snapshot.elements) and matches("checkout_words", snapshot.window):
        return Risk("pay", focused.label if focused else application)
    if focused and focused.kind in _ENTER_CONTROLS | {"tab", "menuitem"}:
        risk = _press(focused, snapshot)
        if risk:
            return risk

    if snapshot.app.get("bundle_id") in safety_rules()["messaging_bundles"]:
        return Risk("send", application)
    if focused and (not focused.enabled or focused.offscreen or focused.seen):
        return Risk("send", focused.label or application)
    if not focused and any(element.focused for element in snapshot.elements):
        return Risk("send", application)
    if not any(element.in_web for element in snapshot.elements):
        return None
    if focused is None:
        return Risk("send", application)
    if focused.kind in _ENTER_CONTROLS:
        return None
    if (focused.role, focused.kind) in {("AXMenuItem", "menuitem"), ("AXTab", "tab")}:
        if focused.enabled and not focused.seen and not _in_form(focused):
            return None

    if search_focus_safe(snapshot):
        return None

    return Risk("send", focused.label or application)


def _key(keys: str, snapshot: Snapshot | None) -> Risk | None:
    combo = _normalized_keys(keys)
    if _in_terminal(snapshot):
        return Risk("terminal", combo)
    if combo.rsplit("+", 1)[-1] in _ERASE_KEYS:
        return _erase(combo, snapshot)
    if kind := _shortcuts().get(combo):
        return Risk(kind, combo)
    if combo == "enter":
        return _enter(snapshot)

    return None


def _typing(action: Action, target: Element | None, snapshot: Snapshot | None) -> Risk | None:
    field = target or _focused(snapshot)
    if field and is_protected(field):
        return Risk("credentials", field.label or field.kind)
    if not field and snapshot and any(is_protected(element) for element in snapshot.elements if element.focused):
        return Risk("credentials", "")
    if _in_terminal(snapshot) or is_terminal(field):
        # The command names the effect (`ls` is not `rm -rf ~`); a vault placeholder in it is masked.
        return Risk("terminal", mask_command(action.text or "") or (field.label if field else ""))

    return None


def _classify(action: Action, snapshot: Snapshot | None) -> Risk | None:
    target = snapshot.get(action.target) if snapshot and action.target is not None else None
    if action.verb == "confirm":
        return Risk("model", action.text or "")
    if action.verb == "key":
        return _key(action.text or "", snapshot)
    if action.verb in ("type", "paste"):
        return _typing(action, target, snapshot)
    if action.verb == "tab" and action.text == "close" and _in_terminal(snapshot):
        return Risk("terminal", "cmd+w")
    if action.verb in ("press", "open", "drag"):
        if _in_terminal(snapshot) and (not target or target.kind != "menu"):
            return Risk("terminal", target.label if target else "")
        if action.verb != "drag":
            return _press(target, snapshot)
        if target and is_terminal(target):
            return Risk("terminal", target.label)
        if target and snapshot:
            return drop_risk(action, target, snapshot)

    return None


def classify(action: Action, snap: Snapshot | None) -> Risk | None:
    """Describe the confirmation an effect needs, independently of the planner."""
    risk = _classify(action, snap)
    if risk is None:
        return None

    return replace(risk, app=snap.app.get("name", "") if snap else "")


def question(risk: Risk, lang_code: str) -> str:
    """Describe the effect without treating a credential control as text entry."""
    pack = lang.load(lang_code)
    if risk.ask == "credential_press":
        return safety_rules()[risk.ask][pack.code].format(what=risk.what)

    return pack.question(risk.ask or risk.kind, risk.what)


class StopFlag:
    def __init__(self) -> None:
        self._event = threading.Event()

    def set(self) -> None:
        """Stop the active command."""
        self._event.set()

    def clear(self) -> None:
        """Reset cancellation for the next command."""
        self._event.clear()

    def is_set(self) -> bool:
        """Check whether cancellation is pending."""
        return self._event.is_set()


class Confirmer:
    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        """Return True only on explicit approval."""
        raise NotImplementedError


class DenyAll(Confirmer):
    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        """Deny every requested action."""
        return False


class AllowAll(Confirmer):
    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        """Accept a simulated action in tests."""
        return True


class DialogConfirmer(Confirmer):
    def __init__(self, timeout: float = 30.0):
        self.timeout = timeout

    def ask(self, question, risk, lang_code):
        pack = lang.load(lang_code)
        c = pack.confirm
        yes, no, title = str(c.get("button_yes", "OK")), str(c.get("button_no", "Cancel")), str(c.get("title", ""))
        q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
        script = (f"display dialog {q(question)} with title {q(title)} buttons {{{q(no)}, {q(yes)}}} "
                  f"default button {q(no)} cancel button {q(no)} with icon caution giving up after {int(self.timeout)}")
        try:
            r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True,
                               timeout=self.timeout + 5)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return r.returncode == 0 and f"button returned:{yes}" in r.stdout and "gave up:true" not in r.stdout
