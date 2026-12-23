from __future__ import annotations

from dataclasses import replace
from functools import cache
from typing import Literal

from . import lang, pastecontrols, savefiles, strictness
from .actions import Action
from .axtree import safety_rules
from .consent import (Approval as Approval, Consent as Consent, Risk, rows_an_erase_reaches,
                      action_fingerprint as action_fingerprint,
                      deletion_state_matches as deletion_state_matches)
from .droprisk import drop_risk
from .files.words import TRASH
from .pastecontrols import is_paste_key as is_paste_key, normalized_keys as normalized_keys
from .risklabels import is_protected, is_terminal, label_risk, mask_command, matches, writes_a_document
from .snapshot import Element, Snapshot
from .stopflag import StopFlag as StopFlag

_EDIT_ROLES = {"AXTextField", "AXTextArea", "AXSearchField"}
_EDIT_KINDS = {"textfield", "textarea", "searchfield"}
_CELL_KINDS = frozenset({"cell", "table", "grid"})     # Enter there goes to the next cell
_ENTER_CONTROLS = {"button", "link", "menu", "menubutton", "popup"}
_ERASE_KEYS = {"delete", "forwarddelete"}
_MAX_SELECTED_NAMES = 3


def is_erase(action: Action) -> bool:
    """Recognize deletion keys including aliases and modified shortcuts."""
    return action.verb == "key" and normalized_keys(action.text or "").rsplit("+", 1)[-1] in _ERASE_KEYS


@cache
def _shortcuts() -> dict[str, str]:
    return {normalized_keys(combo): kind
            for kind, combos in safety_rules()["risky_keys"].items() for combo in combos}


def _focused(snapshot: Snapshot | None) -> Element | None:
    controls = [element for element in snapshot.elements if element.focused] if snapshot else []
    editable = [element for element in controls if _can_edit(element)]

    return editable[0] if len(editable) == 1 else (controls[0] if len(controls) == 1 else None)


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
    return (element.enabled and not element.offscreen and not element.seen
            and element.role in _EDIT_ROLES and element.kind in _EDIT_KINDS)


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

    editor = field if field and _can_edit(field) else None
    selected = rows_an_erase_reaches(snapshot, editor) if snapshot else []
    if combo in _ERASE_KEYS and editor and not selected:
        return None

    names = [row.label for row in selected[:_MAX_SELECTED_NAMES] if row.label]
    if len(selected) > _MAX_SELECTED_NAMES:
        names.append(f"+{len(selected) - _MAX_SELECTED_NAMES}")

    return Risk("delete", ", ".join(names) or combo)


def _paste_control_risk(element: Element, snapshot: Snapshot) -> Risk | None:
    field = _focused(snapshot)
    if field and is_protected(field):
        return Risk("credentials", field.label or field.kind)
    if any(is_protected(item) for item in snapshot.elements if item.focused):
        return Risk("credentials", "")
    if _in_terminal(snapshot):
        return Risk("terminal", element.label or element.kind)

    return None


def _press(element: Element | None, snapshot: Snapshot | None) -> Risk | None:
    if element is None or snapshot is None:
        return None

    if pastecontrols.is_paste_element(element):
        risk = _paste_control_risk(element, snapshot)
        if risk is not None:
            return risk

    label = element.label
    if kind := label_risk(label):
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
    if focused.kind in _ENTER_CONTROLS or (focused.kind in _CELL_KINDS and not strictness.is_strict()):
        return None
    if (focused.role, focused.kind) in {("AXMenuItem", "menuitem"), ("AXTab", "tab")}:
        if focused.enabled and not focused.seen and not _in_form(focused):
            return None

    if search_focus_safe(snapshot) or writes_a_document(focused, snapshot.elements):
        return None
    return Risk("send", focused.label or application)


def _paste_activation_risk(combo: str, snapshot: Snapshot | None) -> Risk | None:
    if snapshot is None or not pastecontrols.is_paste_activation_key(combo):
        return None
    focused = pastecontrols.focused_paste_element(snapshot)

    return _paste_control_risk(focused, snapshot) if focused is not None else None


def _key(keys: str, snapshot: Snapshot | None) -> Risk | None:
    combo = normalized_keys(keys)
    if is_paste_key(keys):
        return _typing(Action("paste"), None, snapshot)
    if (risk := _paste_activation_risk(combo, snapshot)) is not None:
        return risk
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
    if target is None and snapshot and any(is_protected(element) for element in snapshot.elements if element.focused):
        return Risk("credentials", "")
    if _in_terminal(snapshot) or is_terminal(field):
        # The command names the effect (`ls` is not `rm -rf ~`); a vault placeholder in it is masked.
        return Risk("terminal", mask_command(action.text or "") or (field.label if field else ""))

    return None


def _overwrite(action: Action) -> Risk | None:
    path = savefiles.resolved(action.text or "")

    return Risk("overwrite", path) if savefiles.holds_document(path) else None


def _classify(action: Action, snapshot: Snapshot | None, target: Element | None = None) -> Risk | None:
    if target is None and snapshot is not None and action.target is not None:
        target = snapshot.get(action.target)
    if action.verb in ("confirm", TRASH):
        return Risk("delete" if action.verb == TRASH else "model", action.text or "")
    if action.verb == "save":
        return _overwrite(action)
    if action.verb == "key":
        return _key(action.text or "", snapshot)
    if action.verb in ("type", "paste"):
        return _typing(action, target, snapshot)
    if action.verb == "tab" and action.text == "close" and _in_terminal(snapshot):
        return Risk("terminal", "cmd+w")
    if action.verb in ("press", "open", "menu") and snapshot is not None and pastecontrols.is_paste_element(target):
        risk = _paste_control_risk(target, snapshot)
        if risk is not None:
            return risk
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


def classify(action: Action, snap: Snapshot | None, target: Element | None = None) -> Risk | None:
    """Classify an effect locally, independently of the planner, on the target the caller resolved."""
    risk = _classify(action, snap, target)
    if risk is None:
        return None

    return replace(risk, app=snap.app.get("name", "") if snap else "")


def question(risk: Risk, lang_code: str) -> str:
    """Describe the effect without treating a credential control as text entry."""
    pack = lang.load(lang_code)
    if risk.ask == "credential_press":
        return safety_rules()[risk.ask][pack.code].format(what=risk.what)

    return pack.question(risk.ask or risk.kind, risk.what)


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


type ActionPolicy = Confirmer | Literal["direct"]


def execution_policy(choice: str | Confirmer) -> ActionPolicy:
    """Use direct execution unless a caller explicitly selects a stricter policy."""
    if isinstance(choice, Confirmer) or choice == "direct":
        return choice
    if choice == "dialog":
        from .host.dialog import DialogConfirmer

        return DialogConfirmer()

    return DenyAll()
