from __future__ import annotations

from collections.abc import Callable

from . import privacy
from .snapshot import Snapshot


def is_browser_bundle(bundle_id: str | None) -> bool:
    """Whether `bundle_id` names a configured browser."""
    if not bundle_id:
        return False

    from .fast import config

    return bundle_id in (config().get("browser_bundles") or [])


def is_private_place(url: str | None, bundle_id: str | None) -> bool:
    """Whether a place is private or a browser page without a readable address."""
    if privacy.is_private(url, bundle_id):
        return True
    if url:
        return False

    return is_browser_bundle(bundle_id)


def is_private_snapshot(snapshot: Snapshot | None) -> bool:
    """Whether a snapshot belongs to a private place or an unreadable browser page."""
    if snapshot is None:
        return False

    app = snapshot.app or {}
    binding = snapshot.binding
    url = binding.url if binding is not None else ""

    return is_private_place(url, app.get("bundle_id"))


def snapshot_browser_matches(snapshot: Snapshot | None, reader: object | None) -> bool:
    """Whether a snapshot's browser, when it is one, matches the browser in front; fails closed."""
    if snapshot is None:
        return False

    bundle_id = (snapshot.app or {}).get("bundle_id")
    if not is_browser_bundle(bundle_id):
        return True

    ask = getattr(reader, "front", None)
    if not callable(ask):
        return False

    try:
        front = ask()
    except Exception:  # noqa: BLE001  an unreadable front cannot vouch for a browser read
        return False

    front_bundle_id = front.get("bundle_id") if isinstance(front, dict) else None

    return isinstance(front_bundle_id, str) and bool(front_bundle_id) and front_bundle_id == bundle_id


def snapshot_may_stand(snapshot: Snapshot | None, reader: object | None) -> bool:
    """Whether a snapshot may still be used: not private and still from the browser in front."""
    if snapshot is None or is_private_snapshot(snapshot):
        return False

    return snapshot_browser_matches(snapshot, reader)


def is_private_front(reader: object | None, front_url: Callable[[], str | None]) -> bool:
    """Whether what is in front is private, unreadable or cannot be probed; fails closed."""
    try:
        ask = getattr(reader, "front", None)
        front = ask() if callable(ask) else None
        bundle_id = front.get("bundle_id") if isinstance(front, dict) else None
        url = front_url()
    except Exception:  # noqa: BLE001  an unreadable front or address fails closed
        return True

    return is_private_place(url, bundle_id)
