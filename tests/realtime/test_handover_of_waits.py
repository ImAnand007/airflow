from __future__ import annotations

from runtime.realtime.tools import instructions, table


def test_a_live_conversation_is_told_to_hand_over_what_waits_for_something() -> None:
    task = next(tool for tool in table() if tool.name == "task")

    assert "when something happens that has not happened yet" in " ".join(task.description.split())
    assert "once something happens that has not happened yet" in " ".join(instructions().split())
