from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Protocol

from .axtree import is_secure_subrole

ATTRIBUTE_UNSUPPORTED = -25205
TEXT_EDITOR_ROLES = ("AXTextField", "AXTextArea", "AXSearchField", "AXComboBox")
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
class TextChange:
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


def is_secure_field(accessibility: Accessibility, handle: object) -> bool:
    """Whether the element says it is a secure field, read from its subrole alone."""
    attributes = accessibility.attrs(handle, ("AXRole", "AXSubrole"))

    return is_secure_subrole(str(attributes.get("AXSubrole") or ""))


def is_text_editor(accessibility: Accessibility, handle: object) -> bool:
    """Whether the element is a plain editable text field whose value can be written."""
    attributes = accessibility.attrs(handle, ("AXRole", "AXSubrole", "AXEnabled"))
    if attributes.get("AXRole") not in TEXT_EDITOR_ROLES or attributes.get("AXEnabled") is False:
        return False
    if is_secure_subrole(str(attributes.get("AXSubrole") or "")):
        return False

    return isinstance(accessibility.attr(handle, "AXValue"), str)


def can_selection_take_text(accessibility: Accessibility, handle: object, text: str) -> bool:
    """Whether the field's own selection stands for the whole value the typed text brings: it is
    the whole value, or a pre-selected part whose unselected tail the text already carries."""
    if is_secure_field(accessibility, handle):
        return False

    value = attribute_text(accessibility, handle, "AXValue")
    if not value:
        return False

    selected = attribute_text(accessibility, handle, "AXSelectedText")
    if not selected:
        return False

    return selected == value or has_text_carrying_the_tail(value, selected, text)


def has_text_carrying_the_tail(value: str, selected: str, text: str) -> bool:
    """Whether typed text already ends with what follows a selection that starts the value.

    An app that pre-selects the start of a value leaves the rest outside the selection. Typing the
    full new value there would keep that rest as a tail; when the text carries it, the person means
    the whole value. The rule holds only when the selected text sits nowhere else, so where the
    selection is can be told from the text: a selection that could be elsewhere stands for its own
    part.
    """
    if not value.startswith(selected) or value.count(selected) != 1:
        return False

    tail = value[len(selected):]

    return bool(tail) and text.endswith(tail)


def select_whole(accessibility: Accessibility, handle: object) -> bool:
    """Select all the text a field says it holds; False when it holds none or takes no selection."""
    try:
        text = accessibility.attr_raw(handle, "AXValue")
        if not isinstance(text, str) or not text:
            return False
        length = len(text.encode("utf-16-le")) // 2            # accessibility counts as the system does
        make = getattr(accessibility.AS, "AXValueCreate", None)
        whole = make(accessibility.AS.kAXValueCFRangeType, (0, length)) if make is not None else (0, length)

        return accessibility.set_attr(handle, "AXSelectedTextRange", whole) in (0, None, True)
    except Exception:  # noqa: BLE001  a field that cannot be asked was not selected
        return False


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


def replace_text(accessibility: Accessibility, edit: TextChange) -> bool | None:
    """Write once and verify the whole value. None means the element is not an editor to write."""
    if not edit.text or not is_text_editor(accessibility, edit.handle):
        return None

    before = attribute_text(accessibility, edit.handle, "AXValue")
    selected = _selection(accessibility, edit.handle)
    if before is None:
        return False
    if selected is not None and (not selected or selected not in before):
        return False

    replaces_whole = selected is None or has_text_carrying_the_tail(before, selected, edit.text)
    attribute = "AXValue" if replaces_whole else "AXSelectedText"
    if edit.should_stop() or accessibility.set_attr(edit.handle, attribute, edit.text) != 0:
        return False

    after = attribute_text(accessibility, edit.handle, "AXValue")
    if edit.should_stop():
        return False

    if replaces_whole:
        return after == edit.text

    return any(before[:index] + edit.text + before[index + len(selected):] == after
               for index in range(len(before)) if before.startswith(selected, index))
