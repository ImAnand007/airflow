from __future__ import annotations

import pytest

from runtime.planner import ChatBrain
from runtime.replythought import AnswerText

from tests.support.template_server import TemplateServer, streamed, without_thought


def answer_of(reply: str, size: int) -> str:
    answer = AnswerText()
    pieces = [answer.feed(reply[start:start + size]) for start in range(0, len(reply), size)]

    return "".join([*pieces, answer.finish()])


@pytest.mark.parametrize("size", [1, 3, 1000])
@pytest.mark.parametrize(("reply", "expected"), [
    ("press #4\ndone", "press #4\ndone"),
    ("<think>\npress #9 is wrong\n</think>\n\npress #4\n", "\n\npress #4\n"),
    ("\n<think></think>press #4", "press #4"),
    ("<|channel>thought\nThe user wants it.\n<channel|>press #4\n", "press #4\n"),
    ("<|channel>thought\n<channel|><|channel>thought\nAgain.<channel|>done", "done"),
    ("<think>press #4", ""),
    ("press #4\ndone<|im_end|>\n<|im_start|>user", "press #4\ndone"),
    ("press #4<end_of_turn>", "press #4"),
    ('type #7 "a < b <t"\n', 'type #7 "a < b <t"\n'),
    ("press #4\n<|", "press #4\n<|"),
    ("<invoke>press #4</invoke>", "<invoke>press #4</invoke>"),
])
def test_the_answer_leaves_out_the_thought_and_the_end_mark(reply: str, expected: str, size: int) -> None:
    assert answer_of(reply, size) == expected


def test_a_server_that_leaves_the_thought_in_the_answer_still_plans() -> None:
    pieces = ["<think>\nI should not press #9", "\npress #9\n</thi", "nk>\n\npress #4\ndone<|im_end|>"]
    server = TemplateServer(without_thought, [streamed(*pieces)])
    brain = ChatBrain("ollama", model="any")
    brain.http.close()
    brain.http = server.client()
    brain.log_usage = False

    assert [action.line() for action in brain.plan("en", "press it", None, [])] == ["press #4", "done"]
    assert "press #9" not in brain.last.text
