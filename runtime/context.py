"""What the user is looking at when a command starts, for commands that depend on it."""
from __future__ import annotations

from collections import deque
from urllib.parse import urlsplit

from .backgroundedit import attribute_text
from .fast import config

NODE_ATTRIBUTES = ("AXRole", "AXURL", "AXChildren")
MAX_TRAVERSAL_NODES = 400
WEB_SCHEMES = {"http", "https"}


def front_url(reader) -> str | None:
    """The URL of the page in the front browser window, when the front app is a browser."""
    try:
        app = reader.front() or {}
        if not isinstance(app, dict):
            return None
        if app.get("bundle_id") not in (config().get("browser_bundles") or []):
            return None
        pid = app.get("pid")
        if isinstance(pid, bool) or not isinstance(pid, int):
            return None

        accessibility = reader.ax
        application = accessibility.app_element(pid)
        window = (accessibility.attr_raw(application, "AXFocusedWindow")
                  or accessibility.attr_raw(application, "AXMainWindow"))
        if window is None:
            return None

        document_url = _web_url(attribute_text(accessibility, window, "AXDocument"))
        if document_url is not None:
            return document_url

        return _outer_web_area_url(window, accessibility)
    except Exception:  # noqa: BLE001  unreadable accessibility state fails closed
        return None


def _web_url(value: object) -> str | None:
    text = _url_text(value)
    if not text or any(_is_unsafe(character) for character in text):
        return None

    try:
        parsed = urlsplit(text)
        host = parsed.hostname
        port = parsed.port
    except ValueError:
        return None

    if parsed.scheme.lower() not in WEB_SCHEMES or not parsed.netloc or not host:
        return None
    if port is not None and port <= 0:
        return None

    return text


def _url_text(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if value is None:
        return None

    try:
        absolute_string = getattr(value, "absoluteString", None)
        if callable(absolute_string):
            absolute_string = absolute_string()
    except Exception:  # noqa: BLE001  an unreadable platform URL is not a URL
        return None

    return absolute_string if isinstance(absolute_string, str) else None


def _is_unsafe(character: str) -> bool:
    return character.isspace() or ord(character) < 32 or ord(character) == 127


def _outer_web_area_url(window: object, accessibility: object) -> str | None:
    pending: deque[object] = deque([window])
    read_nodes = 0
    found_web_area = False
    web_area_url: str | None = None

    while pending:
        if read_nodes >= MAX_TRAVERSAL_NODES:
            return None
        node = pending.popleft()
        read_nodes += 1
        raw = accessibility.attrs(node, NODE_ATTRIBUTES)
        if not isinstance(raw, dict):
            return None

        role = raw.get("AXRole")
        if not isinstance(role, str):
            return None

        if role == "AXWebArea":
            if found_web_area:
                return None
            found_web_area = True
            web_area_url = _web_url(raw.get("AXURL"))
            if web_area_url is None:
                return None
            continue

        remaining = MAX_TRAVERSAL_NODES - read_nodes - len(pending)
        if not _enqueue_children(pending, raw, remaining):
            return None

    return web_area_url if found_web_area else None


def _enqueue_children(pending: deque[object], raw: dict[str, object], remaining: int) -> bool:
    children = raw.get("AXChildren")
    if children is None:
        return True
    if not isinstance(children, (list, tuple)) or len(children) > remaining:
        return False

    pending.extend(children)

    return True
