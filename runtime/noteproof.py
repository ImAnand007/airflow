from __future__ import annotations

import hashlib
import re
import unicodedata

from .axtree import is_secure_subrole
from .draftprivacy import is_browser_bundle
from .snapshot import Snapshot

EDITOR_ROLE = "AXTextArea"
SECURE_KIND = "securefield"
_RANGE_PATTERN = re.compile(r"loc(?:ation)?\s*[:=]\s*(\d+).*?len(?:gth)?\s*[:=]\s*(\d+)", re.IGNORECASE | re.DOTALL)


class NoteProof:
    def __init__(self) -> None:
        self._reset()

    def prepare(self, reader: object, snapshot: Snapshot, text: str) -> bool:
        """Record proof of the focused Notes editor and the text about to be typed.

        Args:
            reader: Accessibility reader exposing `ax.attr_raw`.
            snapshot: Read of the Notes window before typing.
            text: Multiline text about to be typed.

        Returns:
            Whether the editor and its full raw value are safe to verify.
        """
        self._reset()
        if not isinstance(text, str) or not text:
            return False

        editor, pid = _editor_and_pid(snapshot)
        accessibility = _accessibility(reader)
        if editor is None or pid is None or accessibility is None:
            return False

        handle = getattr(editor, "handle")
        raw_value, raw_selected, raw_range = _read_editor_attributes(accessibility, handle)
        if not isinstance(raw_value, str) or not isinstance(raw_selected, str) or raw_selected != "":
            return False

        digests = _expected_digests(raw_value, text, raw_range)
        if digests is None:
            return False

        self._pid = pid
        self._handle = handle
        self._digests = digests

        return True

    def verifies(self, reader: object, snapshot: Snapshot) -> bool:
        """Confirm the same focused Notes editor holds the exact original plus typed text.

        Args:
            reader: Accessibility reader exposing `ax.attr_raw`.
            snapshot: Fresh read of the Notes window after typing.

        Returns:
            Whether the full text still matches the expected result.
        """
        if self._handle is None or self._pid is None or not self._digests:
            return False

        editor, pid = _editor_and_pid(snapshot)
        if editor is None or pid != self._pid or getattr(editor, "handle", None) != self._handle:
            return False

        accessibility = _accessibility(reader)
        if accessibility is None:
            return False

        raw_value, raw_selected, raw_range = _read_editor_attributes(accessibility, self._handle)
        if not isinstance(raw_value, str) or not isinstance(raw_selected, str) or raw_selected != "":
            return False

        if raw_range is not None and raw_range != "":
            parsed_range = _parse_range(raw_range)
            if parsed_range is None or parsed_range[1] != 0:
                return False

        return _digest(_normalize_line_endings(raw_value)) in self._digests

    def _reset(self) -> None:
        self._pid: int | None = None
        self._handle: object = None
        self._digests: frozenset[str] = frozenset()


def _editor_and_pid(snapshot: Snapshot) -> tuple[object | None, int | None]:
    app = getattr(snapshot, "app", None)
    if not isinstance(app, dict) or not app.get("bundle_id") or is_browser_bundle(app["bundle_id"]):
        return None, None

    pid = app.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return None, None

    elements = getattr(snapshot, "elements", None)
    if not isinstance(elements, list):
        return None, None

    editors = [element for element in elements if _is_editor(element)]
    if len(editors) != 1 or getattr(editors[0], "handle", None) is None:
        return None, None

    return editors[0], pid


def _is_editor(element: object) -> bool:
    if getattr(element, "role", "") != EDITOR_ROLE or getattr(element, "kind", "") == SECURE_KIND:
        return False
    if getattr(element, "secure", False) or is_secure_subrole(str(getattr(element, "subrole", "") or "")):
        return False

    if getattr(element, "in_web", False) or getattr(element, "seen", False):
        return False

    return bool(getattr(element, "focused", False) and getattr(element, "enabled", False)
                and not getattr(element, "offscreen", False))


def _accessibility(reader: object) -> object | None:
    try:
        accessibility = getattr(reader, "ax", None)
    except Exception:
        return None
    if accessibility is None or not callable(getattr(accessibility, "attr_raw", None)):
        return None

    return accessibility


def _read_editor_attributes(accessibility: object, handle: object) -> tuple[object, object, object]:
    try:
        raw_value = accessibility.attr_raw(handle, "AXValue")
        if not isinstance(raw_value, str):
            as_string = getattr(raw_value, "string", None)
            raw_value = as_string() if callable(as_string) else None
        raw_selected = accessibility.attr_raw(handle, "AXSelectedText")
    except Exception:
        return None, None, None

    try:
        raw_range = accessibility.attr_raw(handle, "AXSelectedTextRange")
    except Exception:
        raw_range = None

    if raw_selected is None and raw_range is not None:
        caret = _parse_range(raw_range)
        if caret is not None and caret[1] == 0:
            raw_selected = ""

    return raw_value, raw_selected, raw_range


def _expected_digests(raw_value: str, text: str, raw_range: object) -> frozenset[str] | None:
    if raw_range is None or raw_range == "":
        return _variants_digests({_normalize_line_endings(raw_value + text)})

    parsed_range = _parse_range(raw_range)
    if parsed_range is None or parsed_range[1] != 0:
        return None

    index = _index_at_utf16(raw_value, parsed_range[0])
    if index is None:
        return None

    expected = _normalize_line_endings(raw_value[:index] + text + raw_value[index:])

    return _variants_digests({expected})


def _variants_digests(expected_values: set[str]) -> frozenset[str]:
    variants: set[str] = set()
    for expected in expected_values:
        variants.add(expected)
        variants.add(expected + "\n")
        if expected.endswith("\n"):
            variants.add(expected[:-1])

    return frozenset(_digest(variant) for variant in variants)


def _parse_range(raw_range: object) -> tuple[int, int] | None:
    if isinstance(raw_range, (tuple, list)) and len(raw_range) == 2:
        location, length = raw_range
        return _valid_range(location, length)

    if isinstance(raw_range, str):
        match = _RANGE_PATTERN.search(raw_range)
        return None if match is None else (int(match.group(1)), int(match.group(2)))

    location = getattr(raw_range, "location", None)
    length = getattr(raw_range, "length", None)
    location = location() if callable(location) else location
    length = length() if callable(length) else length
    parsed_range = _valid_range(location, length)
    if parsed_range is not None:
        return parsed_range

    match = _RANGE_PATTERN.search(str(raw_range))

    return None if match is None else (int(match.group(1)), int(match.group(2)))


def _valid_range(location: object, length: object) -> tuple[int, int] | None:
    if isinstance(location, bool) or isinstance(length, bool):
        return None
    if not isinstance(location, int) or not isinstance(length, int):
        return None
    if location < 0 or length < 0:
        return None

    return location, length


def _index_at_utf16(raw_value: str, location: int) -> int | None:
    try:
        units = raw_value.encode("utf-16-le")
    except UnicodeEncodeError:
        return None
    if location * 2 > len(units):
        return None

    try:
        prefix = units[:location * 2].decode("utf-16-le")
    except UnicodeDecodeError:
        return None

    return len(prefix)


def _normalize_line_endings(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _digest(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text)
    return hashlib.sha256(normalized.encode("utf-8", "surrogatepass")).hexdigest()
