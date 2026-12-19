from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from . import draftprivacy, hosts, preferences, privacy
from .snapshot import Snapshot

BLOCKED = "blocked"
MISSING_URL = "missing_url"
_MESSAGES = Path(__file__).resolve().parent.parent / "data" / "browsercommands.yaml"


@dataclass(frozen=True)
class BrowserCommandRequest:
    reader: object
    front_url: Callable[[], str | None]
    snapshot: Snapshot | None
    is_final: bool
    is_step_private: bool = False


@dataclass(frozen=True)
class BrowserCommandVerdict:
    allowed: bool
    reason: str = ""


def is_enabled() -> bool:
    """Whether the person opted in to browser commands; off when unreadable."""
    return preferences.browser_commands()


def evaluate(request: BrowserCommandRequest) -> BrowserCommandVerdict:
    """Decide whether this request may fall back to a blind browser command."""
    if not request.is_final:
        return BrowserCommandVerdict(False)
    if request.is_step_private:
        return BrowserCommandVerdict(False, BLOCKED)
    app, reason = _front_app(request.reader)
    if reason:
        return BrowserCommandVerdict(False, reason)
    return _evaluate_browser(request, app)


def error_message(lang_code: str, reason: str) -> str:
    """The short localized error for a blocked or missing-URL browser command."""
    packs = _messages()
    pack = packs.get(lang_code) or packs.get("en") or {}
    text = pack.get(reason) if isinstance(pack, dict) else None
    if not isinstance(text, str) or not text.strip():
        return ""
    return text.strip()


def _front_app(reader: object) -> tuple[dict, str]:
    ask = getattr(reader, "front", None)
    if not callable(ask):
        return {}, MISSING_URL
    try:
        front = ask()
    except Exception:  # noqa: BLE001  an unreadable front fails closed
        return {}, MISSING_URL
    if not isinstance(front, dict):
        return {}, MISSING_URL
    return front, ""


def _evaluate_browser(request: BrowserCommandRequest, app: dict) -> BrowserCommandVerdict:
    bundle = app.get("bundle_id")
    if not isinstance(bundle, str) or not bundle:
        return BrowserCommandVerdict(False, MISSING_URL)
    if not draftprivacy.is_browser_bundle(bundle):
        return BrowserCommandVerdict(False, BLOCKED)
    if privacy.is_private(None, bundle):
        return BrowserCommandVerdict(False, BLOCKED)
    if _snapshot_blocks(request.snapshot, bundle):
        return BrowserCommandVerdict(False, BLOCKED)
    return _evaluate_address(request, app, bundle)


def _snapshot_blocks(snapshot: Snapshot | None, bundle: str) -> bool:
    if snapshot is None:
        return False
    try:
        if privacy.has_sensitive_content(snapshot):
            return True
        binding = getattr(snapshot, "binding", None)
        url = getattr(binding, "url", "") if binding is not None else ""
        return isinstance(url, str) and bool(url) and privacy.is_private(url, bundle)
    except Exception:  # noqa: BLE001  an unreadable snapshot fails closed
        return True


def _evaluate_address(request: BrowserCommandRequest, app: dict, bundle: str) -> BrowserCommandVerdict:
    try:
        url = request.front_url()
    except Exception:  # noqa: BLE001  a failing address probe fails closed
        return BrowserCommandVerdict(False, MISSING_URL)
    if url:
        return _readable_address(url, bundle)
    try:
        probed = _probe_address(request.reader, app)
    except Exception:  # noqa: BLE001  a failing address probe fails closed
        return BrowserCommandVerdict(False, MISSING_URL)
    if probed is None:
        return BrowserCommandVerdict(True) if is_enabled() else BrowserCommandVerdict(False, MISSING_URL)
    return _readable_address(probed, bundle)


def _readable_address(url: object, bundle: str) -> BrowserCommandVerdict:
    if not isinstance(url, str) or not url.strip():
        return BrowserCommandVerdict(False, MISSING_URL)
    try:
        hosts.canonical_url_host(url)
    except ValueError:
        return BrowserCommandVerdict(False, MISSING_URL)
    if privacy.is_private(url, bundle):
        return BrowserCommandVerdict(False, BLOCKED)
    return BrowserCommandVerdict(False)


def _probe_address(reader: object, app: dict) -> str | None:
    ax = getattr(reader, "ax", None)
    if ax is None:
        return None
    asks = (getattr(ax, "app_element", None), getattr(ax, "attr_raw", None), getattr(ax, "attr", None))
    if not all(callable(ask) for ask in asks):
        raise TypeError("malformed accessibility probe")
    element = asks[0](app.get("pid"))
    window = asks[1](element, "AXFocusedWindow") or asks[1](element, "AXMainWindow")
    if window is None:
        return None
    document = asks[2](window, "AXDocument")
    if isinstance(document, str) and document.startswith("http"):
        return document
    if document is not None and not isinstance(document, str):
        raise TypeError("malformed document address")
    return _walk_web_area(ax, window)


def _walk_web_area(ax: object, window: object) -> str | None:
    attrs = getattr(ax, "attrs", None)
    if not callable(attrs):
        return None
    stack, seen = [window], 0
    while stack and seen < 400:
        node = stack.pop()
        seen += 1
        raw = attrs(node, ["AXRole", "AXURL", "AXChildren"])
        if not isinstance(raw, dict):
            raise ValueError("malformed accessibility attributes")
        url = raw.get("AXURL")
        if raw.get("AXRole") == "AXWebArea" and isinstance(url, str) and url.startswith("http"):
            return url
        children = raw.get("AXChildren") or []
        if not isinstance(children, list):
            raise ValueError("malformed accessibility children")
        stack.extend(children[:25])
    return None


@cache
def _messages() -> dict:
    with open(_MESSAGES, encoding="utf-8") as file:
        data = yaml.safe_load(file)
    if not isinstance(data, dict):
        raise ValueError("browser command messages must be a mapping")
    return data
