from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Protocol

from .axtree import is_secure_subrole

CONFIRM = "AXConfirm"
CANCEL = "AXCancel"
ATTRIBUTE_UNSUPPORTED = -25205
NAME_CONTAINERS = {"AXCell", "AXRow", "AXIcon", "AXList", "AXOutline", "AXBrowser", "AXGrid"}
TEXT_CONVERTERS = ("string", "absoluteString")


class Actions(Protocol):
    def AXUIElementCopyActionNames(self, handle: object, output: None) -> tuple[int, Iterable[str]]: ...

    def AXUIElementCopyAttributeValue(self, handle: object, name: str, output: None) -> tuple[int, object]: ...

    def AXUIElementPerformAction(self, handle: object, action: str) -> int | tuple[int]: ...


class Accessibility(Protocol):
    AS: Actions

    def attr(self, handle: object, name: str) -> object: ...

    def attr_raw(self, handle: object, name: str) -> object: ...

    def attrs(self, handle: object, names: tuple[str, ...]) -> dict[str, object]: ...

    def set_attr(self, handle: object, name: str, text: str) -> int | str: ...


@dataclass(frozen=True)
class NameEdit:
    handle: object
    text: str
    should_stop: Callable[[], bool]


def action_names(accessibility: Accessibility, handle: object) -> set[str]:
    """Read the advertised actions, including native accessibility arrays."""
    try:
        error, names = accessibility.AS.AXUIElementCopyActionNames(handle, None)
        if error != 0 or isinstance(names, (str, bytes, Mapping)):
            return set()

        return {name for name in names if isinstance(name, str)}
    except Exception:  # Native action queries can fail during iteration as well as on dispatch.
        return set()


def can_confirm(accessibility: Accessibility, handle: object) -> bool:
    """Check whether the editor advertises a commit action."""
    return CONFIRM in action_names(accessibility, handle)


def is_name_field(accessibility: Accessibility, handle: object) -> bool:
    """Recognize a plain text field inside a Finder item view."""
    attributes = accessibility.attrs(handle, ("AXRole", "AXSubrole", "AXEnabled"))
    if attributes.get("AXRole") != "AXTextField" or attributes.get("AXEnabled") is False:
        return False

    subrole = str(attributes.get("AXSubrole") or "")
    if is_secure_subrole(subrole) or subrole not in ("", "AXUnknown", "AXStandardTextField"):
        return False

    parent = accessibility.attr_raw(handle, "AXParent")
    return parent is not None and accessibility.attr(parent, "AXRole") in NAME_CONTAINERS


def is_inline_editor(accessibility: Accessibility, handle: object) -> bool:
    """Check for a readable name that can be committed without keys."""
    return (is_name_field(accessibility, handle) and can_confirm(accessibility, handle)
            and isinstance(accessibility.attr(handle, "AXValue"), str))


def attribute_text(accessibility: Accessibility, handle: object, name: str = "AXValue") -> str | None:
    """An attribute's whole text, past the host's cut of the converted read."""
    raw = _raw_attribute(accessibility, handle, name)
    if isinstance(raw, str):
        return raw

    return _host_text(raw)


def _raw_attribute(accessibility: Accessibility, handle: object, name: str) -> object:
    """An attribute as the host hands it over, falling back to the converted read when it is None."""
    try:
        raw = accessibility.attr_raw(handle, name)
    except Exception:  # A read that fails on a vanished element falls back to the converted read.
        raw = None
    if raw is not None:
        return raw

    try:
        return accessibility.attr(handle, name)
    except Exception:
        return None


def _host_text(value: object) -> str | None:
    for converter in TEXT_CONVERTERS:
        method = getattr(value, converter, None)
        if callable(method):
            text = method()
            return text if isinstance(text, str) else None

    return None


def _selection(accessibility: Accessibility, handle: object) -> str | None:
    # The ordinary attribute reader collapses timeouts and unsupported attributes into None.
    try:
        error, selected = accessibility.AS.AXUIElementCopyAttributeValue(handle, "AXSelectedText", None)
    except Exception:  # Without a definite answer, no replacement is safe.
        return ""

    if error == ATTRIBUTE_UNSUPPORTED:
        return None

    return selected if error == 0 and isinstance(selected, str) else ""


def replace_name(accessibility: Accessibility, edit: NameEdit) -> bool | None:
    """Write once and verify the entire name. None means the editor is unsupported."""
    if not edit.text or not is_inline_editor(accessibility, edit.handle):
        return None

    before = attribute_text(accessibility, edit.handle, "AXValue")
    selected = _selection(accessibility, edit.handle)
    if before is None:
        return False
    if selected is not None and (not selected or selected not in before):
        return False

    attribute = "AXValue" if selected is None else "AXSelectedText"
    if edit.should_stop() or accessibility.set_attr(edit.handle, attribute, edit.text) != 0:
        return False

    after = attribute_text(accessibility, edit.handle, "AXValue")
    if edit.should_stop():
        return False

    if selected is None:
        verified = after == edit.text
    else:
        verified = any(before[:index] + edit.text + before[index + len(selected):] == after
                       for index in range(len(before)) if before.startswith(selected, index))

    if not verified:
        cancel(accessibility, edit.handle, edit.should_stop)

    return verified


def confirm(accessibility: Accessibility, handle: object, should_stop: Callable[[], bool] = lambda: False) -> bool:
    """Commit only a supported edit that is still safe to perform."""
    return can_confirm(accessibility, handle) and not should_stop() and _perform(accessibility, handle, CONFIRM)


def cancel(accessibility: Accessibility, handle: object, should_stop: Callable[[], bool] = lambda: False) -> bool:
    """Cancel only a supported edit that is still safe to perform."""
    if CANCEL not in action_names(accessibility, handle) or should_stop():
        return False

    return _perform(accessibility, handle, CANCEL)


def _perform(accessibility: Accessibility, handle: object, action: str) -> bool:
    try:
        answer = accessibility.AS.AXUIElementPerformAction(handle, action)
        return (answer[0] if isinstance(answer, tuple) else answer) == 0
    except Exception:  # A native failure leaves the outcome unknown. Never retry it as a key.
        return False
