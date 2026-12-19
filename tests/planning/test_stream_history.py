from pathlib import Path

from runtime.conversation import Conversation
from tests.planning.test_stream_interruption import DONE, Harness, sse, start


def test_replanning_keeps_only_delivered_lines_in_the_assistant_turn(tmp_path: Path) -> None:
    exchange = Conversation("system")
    planner = Harness(tmp_path, [[sse("read\npress #4\npartial"), DONE]])
    try:
        stream, line = start(planner.dispatch, exchange)
        assert line == "read"
        stream.close()
        assert exchange.messages[-1] == {"role": "assistant", "content": "read"}
    finally:
        planner.close()
