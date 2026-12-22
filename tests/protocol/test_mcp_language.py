import pytest

from runtime.mcp import wire
from runtime.mcp.facade import ServiceFacade
from runtime.mcp.names import JUDGE_TOOL, RUN_TASK_TOOL
from runtime.mcp.tools import build_tools
from tests.protocol.test_mcp_facade import FakeLive, FakeService
from tests.protocol.test_mcp_harness import FakeFacade


class LanguageService(FakeService):
    def __init__(self, live: FakeLive, lang: str) -> None:
        super().__init__(live)
        self.lang = lang


def ask(question: str, language: dict[str, str], lang: str = "auto") -> str:
    live = FakeLive()
    tools = build_tools(ServiceFacade(LanguageService(live, lang)))
    tools.call({"name": JUDGE_TOOL, "arguments": {"question": question, **language}})

    return live.finished[0][1]


@pytest.mark.parametrize("language", [{}, {"language": "auto"}, {"language": ""}])
@pytest.mark.parametrize(("text", "expected"), [("abrí las notas", "es"), ("open the notes", "en")])
def test_a_request_without_a_fixed_language_is_read_in_its_own(
    text: str, expected: str, language: dict[str, str],
) -> None:
    assert ask(text, language) == expected


def test_a_language_fixed_on_the_command_line_is_kept() -> None:
    assert ask("abrí las notas", {"language": "auto"}, lang="en") == "en"


def test_a_language_the_agent_names_wins_over_the_text() -> None:
    assert ask("abrí las notas", {"language": "en"}) == "en"


@pytest.mark.parametrize("language", ["en-US", "EN", "zz", "../en", 3, ["en"]])
def test_a_language_with_no_pack_is_rejected_before_the_task_starts(language: object) -> None:
    facade = FakeFacade()

    with pytest.raises(wire.RpcError) as raised:
        build_tools(facade).call({"name": RUN_TASK_TOOL, "arguments": {"text": "open notes", "language": language}})

    assert raised.value.code == wire.INVALID_PARAMS
    assert "auto" in raised.value.message
    assert facade.tasks_started == []
