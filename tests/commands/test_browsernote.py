from __future__ import annotations

from types import SimpleNamespace

import pytest

from runtime.sessionfront import SessionFront

CHROME, SAFARI = "/Applications/Google Chrome.app", "/Applications/Safari.app"


def note(in_use: str | None) -> str:
    return SessionFront._browser_note(SimpleNamespace(ex=SimpleNamespace(browser=in_use)))


@pytest.mark.parametrize(("in_use", "name"), [(None, "Google Chrome"), (SAFARI, "Safari")])
def test_the_planner_is_told_which_browser_pages_open_in(
        in_use: str | None, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("runtime.fast.default_browser", lambda: CHROME)

    assert f"browser is {name}:" in note(in_use)
    assert "Never open another browser" in note(in_use) and ".app" not in note(in_use)


def test_nothing_is_said_when_the_browser_is_not_known(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("runtime.fast.default_browser", lambda: None)

    assert note(None) == ""
