from __future__ import annotations

from .snapshot import Snapshot


def is_browser_bundle(bundle_id: str | None) -> bool:
    """Whether `bundle_id` names a configured browser."""
    if not bundle_id:
        return False

    from .fast import config

    return bundle_id in (config().get("browser_bundles") or [])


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
