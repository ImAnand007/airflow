from __future__ import annotations

from urllib.parse import urlsplit

OPEN_LINES = ("open_app ", "open_path ", "open_url ")


def opening_line(start: tuple[str, ...]) -> str:
    """The last start line that opens an app, a folder or a page: the one the stage check reads."""
    return next((line for line in reversed(start) if line.startswith(OPEN_LINES)), "")


def check_stage_url(state: dict, arg: object) -> tuple[bool, str]:
    """The stage page is in front: the requested address, or the page it redirected to on the same host."""
    front = str(state.get("url") or "")
    if same_page(str(arg), front):
        return True, ""
    return False, f"the page is {front[:80]!r}, not the stage address {arg!r}"


def same_page(requested: str, front: str) -> bool:
    """Whether the front page is the requested address, normalised, or the page it redirected to."""
    requested_host, requested_path, requested_query = address(requested)
    front_host, front_path, front_query = address(front)
    if requested_host != front_host:
        return False
    if (requested_path, requested_query) == (front_path, front_query):
        return True
    return last_segment(requested_path) in front_path


def address(url: str) -> tuple[str, str, str]:
    """The host without www, the path without a trailing slash and the query of an address."""
    parts = urlsplit(url.strip())
    return (parts.hostname or "").removeprefix("www."), parts.path.rstrip("/"), parts.query


def last_segment(path: str) -> str:
    """The last path segment of an address, empty for the site root."""
    return path.rsplit("/", 1)[-1]
