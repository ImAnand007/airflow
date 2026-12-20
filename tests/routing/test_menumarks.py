from __future__ import annotations

from collections.abc import Iterator

import pytest

from runtime.actions import Action
from runtime.executor import Result
from runtime.snapshot import Snapshot
from tests.routing.test_routing import Commands, Recorder, RulesOnlySession, button


class MenuReader(RulesOnlySession):
    def __init__(self, screen: Commands) -> None:
        super().__init__(screen)
        self.items = ["first"]
        self.fields: dict[str, object] = {"AXRole": "AXMenuBarItem", "AXFrame": [1152, 0, 123, 28],
                                         "AXIdentifier": "com.apple.menuextra.clock"}

    def running_apps(self) -> list[dict[str, object]]:
        return [{"bundle_id": "other", "pid": 80}, {"bundle_id": "com.apple.controlcenter", "pid": 52}]

    def attr_raw(self, handle: object, name: str) -> object:
        if name == "AXExtrasMenuBar":
            assert handle == 52
            return "bar"
        if name == "AXChildren" and handle == "bar":
            return self.items

        return super().attr_raw(handle, name)

    def attrs(self, handle: object, names: list[str]) -> dict[str, object]:
        assert handle in self.items
        if handle == "second":
            return dict(self.fields, AXFrame=[200, 0, 56, 28])
        return self.fields


class MarkRecorder(Recorder):
    frame: list[float] | None = None

    def run(self, action: Action, snap: Snapshot | None, lang_code: str, wait: bool = True) -> Result:
        assert action.verb == "draw" and action.shape == "arrow"
        assert snap and action.target and snap.get(action.target)
        self.frame = snap.get(action.target).frame
        return super().run(action, snap, lang_code, wait)


@pytest.fixture
def live() -> Iterator[Commands]:
    commands = Commands()
    commands.session = MenuReader(commands)
    commands.ex = MarkRecorder(commands)
    commands.snapshot.add([button("Clock")])
    try:
        yield commands
    finally:
        commands.close()


@pytest.mark.parametrize("code, text", [
    ("es", "señalame dónde está el reloj de la compu"),
    ("es", "señalame dónde está el reloj de la Mac arriba"),
    ("es", "dónde está el reloj"),
    ("en", "show me where the clock is on my Mac"),
    ("en", "where is the clock in the menu bar"),
])
def test_clock_is_marked_outside_the_active_window(live: Commands, code: str, text: str) -> None:
    report = live.finish(text, code)
    assert len(live.ex.lines) == 1 and live.ex.frame == [1152, 0, 123, 28]
    assert not report.error and not report.cloud_calls


def test_localized_status_description_works_without_identifier(live: Commands) -> None:
    live.session.fields.update(AXIdentifier=None, AXDescription="Reloj")
    live.finish("mostrame dónde está el reloj", "es")
    assert live.ex.frame == [1152, 0, 123, 28]


@pytest.mark.parametrize("change", ["missing", "ambiguous", "hidden", "invalid", "unrelated"])
def test_no_guess_if_the_status_item_is_not_identifiable(live: Commands, change: str) -> None:
    if change == "missing":
        live.session.items = []
    if change == "ambiguous":
        live.session.items.append("second")
    if change == "hidden":
        live.session.fields["AXHidden"] = True
    if change == "invalid":
        live.session.fields["AXFrame"] = [4, 0, -2, 30]
    if change == "unrelated":
        live.session.fields.update(AXIdentifier="other", AXTitle="Next meeting")
    report = live.finish("señalame dónde está el reloj de la compu", "es")
    assert report.error and not live.ex.lines


def test_a_different_status_item_is_drawn_from_its_own_frame(live: Commands) -> None:
    live.session.fields.update(AXIdentifier="com.apple.menuextra.battery", AXFrame=[840, 0, 32, 24])
    live.finish("where is the battery", "en")
    assert live.ex.frame == [840, 0, 32, 24]
