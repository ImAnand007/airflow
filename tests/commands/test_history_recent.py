from __future__ import annotations

from runtime import recent, wire
from runtime.binding import Binding
from runtime.command_owner import CommandOwner
from runtime.historyclear import handle_history_clear
from runtime.snapshot import Snapshot


class Report:
    actions = [{"line": "press #4", "status": "done"}]


def screen() -> Snapshot:
    return Snapshot(app={"bundle_id": "com.apple.Notes"}, binding=Binding(window="Notes", url=""))


class LiveWithRecent:
    def __init__(self) -> None:
        self.command_owner = CommandOwner()
        self.recent = recent.Recent(clock=lambda: 0.0)
        self.recent.record(screen(), recent.Exchange.of("open the settings", Report(), False))

    def clear_history(self) -> int:
        return 2


def test_clearing_history_forgets_the_recent_exchange() -> None:
    live = LiveWithRecent()
    sent: list[object] = []

    handle_history_clear(live, sent.append)

    use = live.recent.use("none", screen(), planner=object())
    assert use.active is False
    assert sent == [wire.HistoryCleared(2)]


def test_history_that_cannot_be_cleared_is_reported_and_the_command_released() -> None:
    live = LiveWithRecent()
    sent: list[object] = []

    def refuse() -> int:
        raise OSError("unsafe recall file")

    live.clear_history = refuse
    handle_history_clear(live, sent.append)

    assert sent == [wire.Error("unsafe recall file", False)]

    live.clear_history = lambda: 2
    handle_history_clear(live, sent.append)

    assert sent[-1] == wire.HistoryCleared(2)
