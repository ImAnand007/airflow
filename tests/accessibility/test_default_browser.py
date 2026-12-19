from __future__ import annotations

import pytest

from runtime import fast, host


class FakeApps:
    def __init__(self, default: str | None = None):
        self.default = default
        self.default_calls = 0

    def default_browser(self) -> str | None:
        self.default_calls += 1
        return self.default


class FakeHost:
    def __init__(self, apps: FakeApps):
        self.apps = apps


class UnsupportedHost:
    @property
    def apps(self) -> FakeApps:
        raise NotImplementedError


@pytest.fixture(autouse=True)
def clean_browser_environment(monkeypatch):
    monkeypatch.delenv("FREEFALL_BROWSER", raising=False)
    monkeypatch.delenv("CHE_BROWSER", raising=False)
    yield
    host.set_host(None)


def test_default_browser_asks_the_host_for_the_system_default():
    apps = FakeApps(default="/Applications/Safari.app")
    host.set_host(FakeHost(apps))

    assert fast.default_browser() == "/Applications/Safari.app"
    assert apps.default_calls == 1


def test_forced_browser_wins_over_the_system_default(monkeypatch):
    apps = FakeApps(default="/Applications/Safari.app")
    host.set_host(FakeHost(apps))
    monkeypatch.setenv("FREEFALL_BROWSER", "Firefox")
    monkeypatch.setattr(fast.apps, "resolve", lambda name: ("/Applications/Firefox.app", "exact"))

    assert fast.default_browser() == "/Applications/Firefox.app"
    assert apps.default_calls == 0


def test_unknown_forced_browser_falls_back_to_the_system_default(monkeypatch):
    apps = FakeApps(default="/Applications/Safari.app")
    host.set_host(FakeHost(apps))
    monkeypatch.setenv("FREEFALL_BROWSER", "Missing")
    monkeypatch.setattr(fast.apps, "resolve", lambda name: None)

    assert fast.default_browser() == "/Applications/Safari.app"
    assert apps.default_calls == 1


def test_default_browser_returns_none_when_the_system_has_no_default():
    host.set_host(FakeHost(FakeApps()))

    assert fast.default_browser() is None


def test_default_browser_returns_none_when_the_platform_has_no_host():
    host.set_host(UnsupportedHost())

    assert fast.default_browser() is None
