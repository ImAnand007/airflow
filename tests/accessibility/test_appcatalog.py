from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from runtime import apps, fast, host
from runtime.host import appcatalog

if TYPE_CHECKING:
    from tests.conftest import _FakeAppCatalog


class _Catalog:
    def __init__(self, app_paths: dict[str, str], browser_path: str | None,
                 path_app: str | None = None) -> None:
        self.app_paths = dict(app_paths)
        self.browser_path = browser_path
        self.path_app = path_app
        self.index_calls = 0
        self.browser_lookups = 0
        self.browser_checks: list[str] = []
        self.path_lookups = 0

    def index(self) -> dict[str, str]:
        """Return the configured app inventory."""
        self.index_calls += 1
        return dict(self.app_paths)

    def default_browser(self) -> str | None:
        """Return the configured default browser and count lookups."""
        self.browser_lookups += 1
        return self.browser_path

    def default_for_path(self, path: str) -> str | None:
        """Return the configured app a path opens with and count lookups."""
        self.path_lookups += 1
        return self.path_app

    def is_browser(self, app_path: str) -> bool:
        """Return whether the path matches the configured browser."""
        self.browser_checks.append(app_path)
        return app_path == self.browser_path


class _HostApps:
    def __init__(self, browser_path: str | None, path_app: str | None = None) -> None:
        self.browser_path = browser_path
        self.path_app = path_app
        self.browser_lookups = 0
        self.path_lookups = 0

    def default_browser(self) -> str | None:
        """Return the configured host browser and count lookups."""
        self.browser_lookups += 1
        return self.browser_path

    def default_for_path(self, path: str) -> str | None:
        """Return the configured host app for a path and count lookups."""
        self.path_lookups += 1
        return self.path_app


class _Host:
    def __init__(self, apps_adapter: _HostApps) -> None:
        self.apps = apps_adapter


@pytest.fixture(autouse=True)
def clean_browser_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FREEFALL_BROWSER", raising=False)
    monkeypatch.delenv("CHE_BROWSER", raising=False)


def test_the_injected_catalog_supplies_installed_apps_and_resolution() -> None:
    catalog = _Catalog(
        {"safari": "/Applications/Safari.app", "notas": "/System/Applications/Notes.app"},
        "/Applications/Firefox.app",
    )
    previous = appcatalog.use(catalog)
    try:
        assert apps.index() == catalog.app_paths
        assert apps.resolve("Safari") == ("/Applications/Safari.app", "exact")
        assert catalog.index_calls == 2
    finally:
        appcatalog.use(previous)


def test_the_injected_catalog_supplies_the_default_browser() -> None:
    catalog = _Catalog({}, "/Applications/Firefox.app")
    previous = appcatalog.use(catalog)
    try:
        assert fast.default_browser() == "/Applications/Firefox.app"
        assert catalog.browser_lookups == 1
    finally:
        appcatalog.use(previous)


def test_the_injected_catalog_supplies_the_app_a_path_opens_with() -> None:
    catalog = _Catalog({}, None, path_app="/System/Applications/Notes.app")
    previous = appcatalog.use(catalog)
    try:
        assert apps.default_for_path("/Users/ana/Documents") == "/System/Applications/Notes.app"
        assert catalog.path_lookups == 1
    finally:
        appcatalog.use(previous)


def test_the_app_a_path_opens_with_is_asked_of_the_host_without_a_catalog() -> None:
    host_apps = _HostApps(None, path_app="/System/Applications/Notes.app")
    previous = appcatalog.use(None)
    host.set_host(_Host(host_apps))
    try:
        assert apps.default_for_path("/Users/ana/Documents") == "/System/Applications/Notes.app"
        assert host_apps.path_lookups == 1
    finally:
        host.set_host(None)
        appcatalog.use(previous)


def test_the_system_folder_app_is_indexed_although_it_is_not_in_the_app_folders(tmp_path) -> None:
    folder_app = tmp_path / "Files.app"
    folder_app.mkdir()
    catalog = _Catalog({}, None, path_app=str(folder_app))
    previous = appcatalog.use(catalog)
    try:
        assert apps._system_folder_app() == [str(folder_app)]
    finally:
        appcatalog.use(previous)


def test_a_folder_app_that_is_not_there_is_not_indexed(tmp_path) -> None:
    catalog = _Catalog({}, None, path_app=str(tmp_path / "Missing.app"))
    previous = appcatalog.use(catalog)
    try:
        assert apps._system_folder_app() == []
    finally:
        appcatalog.use(previous)


def test_the_injected_catalog_supplies_browser_detection() -> None:
    catalog = _Catalog({}, "/Applications/Firefox.app")
    previous = appcatalog.use(catalog)
    try:
        assert apps.is_browser("/Applications/Firefox.app") is True
        assert apps.is_browser("/Applications/Notes.app") is False
        assert catalog.browser_checks == ["/Applications/Firefox.app", "/Applications/Notes.app"]
    finally:
        appcatalog.use(previous)


def test_a_forced_browser_name_resolves_against_the_injected_inventory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _Catalog({"firefox": "/Applications/Firefox.app"}, "/Applications/Safari.app")
    monkeypatch.setenv("FREEFALL_BROWSER", "Firefox")
    previous = appcatalog.use(catalog)
    try:
        assert fast.default_browser() == "/Applications/Firefox.app"
        assert catalog.browser_lookups == 0
    finally:
        appcatalog.use(previous)


def test_an_unknown_forced_browser_uses_the_injected_default_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    catalog = _Catalog({}, "/Applications/Safari.app")
    monkeypatch.setenv("FREEFALL_BROWSER", "Missing")
    previous = appcatalog.use(catalog)
    try:
        assert fast.default_browser() == "/Applications/Safari.app"
        assert catalog.browser_lookups == 1
    finally:
        appcatalog.use(previous)


def test_use_returns_the_previous_catalog_and_none_restores_the_system_source() -> None:
    first = _Catalog({"notes": "/Applications/Notes.app"}, None)
    second = _Catalog({}, None)
    previous = appcatalog.use(first)
    try:
        assert appcatalog.use(second) is first
        assert appcatalog.current() is second
        assert appcatalog.use(None) is second
        assert appcatalog.current() is None
    finally:
        appcatalog.use(previous)


def test_the_suite_guard_replaces_real_inventory_and_default_browser(
    app_catalog_guard: _FakeAppCatalog,
) -> None:
    assert appcatalog.current() is app_catalog_guard
    assert apps.index() == app_catalog_guard.app_paths
    assert apps.is_browser(app_catalog_guard.browser_path) is True
    assert apps.is_browser("/Applications/Notes.app") is False
    assert fast.default_browser() == app_catalog_guard.browser_path


def test_a_test_host_default_browser_takes_precedence_over_the_suite_guard() -> None:
    host_apps = _HostApps("/Applications/Firefox.app")
    host.set_host(_Host(host_apps))
    try:
        assert fast.default_browser() == "/Applications/Firefox.app"
        assert host_apps.browser_lookups == 1
    finally:
        host.set_host(None)
