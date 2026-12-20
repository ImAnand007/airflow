from __future__ import annotations

from runtime.realtime import tools

EXPECTED_TOOLS = ("act", "find", "check", "say", "mark", "task")


def test_the_tool_table_names_the_six_tools() -> None:
    assert tuple(spec.name for spec in tools.table()) == EXPECTED_TOOLS


def test_every_tool_has_a_description_and_parameters() -> None:
    for spec in tools.table():
        assert spec.description.strip()
        assert spec.parameters.get("properties")


def test_the_session_carries_the_instructions_and_the_tools() -> None:
    setup = tools.setup("es")

    assert setup.language == "es"
    assert setup.tools == tools.table()
    assert "Freefall" in setup.instructions
