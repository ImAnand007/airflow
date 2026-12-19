from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from runtime import preferences
from runtime.plancache import PlanCache

FIXED_DATE = date(2026, 1, 1)


def fixed_clock() -> date:
    return FIXED_DATE


def done(line: str) -> dict[str, str]:
    return {"line": line, "status": "done"}


def cache_at(tmp_path: Path) -> PlanCache:
    return PlanCache(str(tmp_path / "plans.json"), clock=fixed_clock)


@pytest.fixture(autouse=True)
def isolated_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


@pytest.mark.parametrize(
    ("start_url", "end_url", "place"),
    [
        ("https://private.example/", "https://example.org/profile", "example.org"),
        ("https://example.org/", "https://private.example/profile", "private.example"),
    ],
)
def test_a_private_start_or_end_page_is_not_learnt(
    tmp_path: Path, start_url: str, end_url: str, place: str
) -> None:
    preferences.add_private("site", "private.example", path=str(tmp_path / "settings.json"))
    cache = cache_at(tmp_path)

    plan = cache.learn("open profile", place, "en", [done("press #1")], start_url, end_url)

    assert plan is None
    assert cache.items() == []


@pytest.mark.parametrize(
    "actions",
    [
        [done("key cmd+t"), done('open_url "https://private.example/secret"')],
        [done('open_url "https://private.example/secret"'), done("press #1")],
    ],
)
def test_a_private_open_url_inside_a_plan_is_not_learnt(
    tmp_path: Path, actions: list[dict[str, str]]
) -> None:
    preferences.add_private("site", "private.example", path=str(tmp_path / "settings.json"))
    cache = cache_at(tmp_path)

    plan = cache.learn("open secret", "example.org", "en", actions,
                       "https://example.org/", "https://example.org/landing")

    assert plan is None
    assert cache.items() == []


def test_a_user_added_private_site_blocks_lookup_after_learning(tmp_path: Path) -> None:
    cache = cache_at(tmp_path)
    plan = cache.learn("open profile", "example.org", "en", [done("press #1")],
                       None, "https://example.org/profile")

    preferences.add_private("site", "example.org", path=str(tmp_path / "settings.json"))

    assert plan is not None
    assert cache.lookup("open profile", "example.org", "en") is None
    reloaded = PlanCache(str(tmp_path / "plans.json"), clock=fixed_clock)
    assert reloaded.lookup("open profile", "example.org", "en") is None


def test_a_private_app_is_not_learnt(tmp_path: Path) -> None:
    preferences.add_private("app", "com.example.private", path=str(tmp_path / "settings.json"))
    cache = cache_at(tmp_path)

    plan = cache.learn("open panel", "example.org", "en", [done("press #1")], None,
                       "https://example.org/panel", app="com.example.private")

    assert plan is None
    assert cache.items() == []


@pytest.mark.parametrize(
    "url",
    [
        "https://[::1/profile",
        "https://example.org:not-a-port/profile",
        "https://example.org:0/profile",
        "https://user:fake-pass@example.org/profile",
    ],
)
@pytest.mark.parametrize("placement", ["start", "end", "open_url"])
def test_a_malformed_invalid_port_or_userinfo_url_is_not_learnt(
    tmp_path: Path, url: str, placement: str
) -> None:
    cache = cache_at(tmp_path)

    if placement == "open_url":
        plan = cache.learn("open panel", "example.org", "en",
                           [done("key cmd+n"), done(f'open_url "{url}"')], None, None)
    else:
        start_url = url if placement == "start" else None
        end_url = url if placement == "end" else "https://example.org/profile"
        plan = cache.learn("open profile", "example.org", "en", [done("press #1")], start_url, end_url)

    assert plan is None
    assert cache.items() == []


def test_raw_tracking_values_are_not_persisted_in_an_open_url_line_plan(tmp_path: Path) -> None:
    cache = cache_at(tmp_path)
    path = tmp_path / "plans.json"
    line = 'open_url "https://example.org/panel?utm_source=newsletter&ref=affiliate&q=1"'

    plan = cache.learn("open panel", "example.org", "en",
                       [done("key cmd+n"), done(line)], None, None)

    stored = path.read_text(encoding="utf-8") if path.exists() else ""
    if plan is not None:
        assert all("utm_source" not in action for action in plan.lines)
    for raw in ("utm_source", "ref=affiliate", "newsletter", "affiliate"):
        assert raw not in stored


def test_tracking_parameters_are_still_removed_from_a_url_plan(tmp_path: Path) -> None:
    cache = cache_at(tmp_path)

    plan = cache.learn("open profile", "example.org", "en", [done("press #1")], None,
                       "https://example.org/profile?utm_source=newsletter&q=1")

    assert plan is not None and plan.kind == "url"
    assert plan.url == "https://example.org/profile?q=1"
