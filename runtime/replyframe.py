from __future__ import annotations

from collections.abc import Mapping

import httpx

from .linegrammar import ReplyFrame

TEMPLATE_PATH = "/apply-template"
TEMPLATE_TIMEOUT_IN_SECONDS = 2.0     # the server only writes a text: one that takes longer is not going to answer
QUESTION, THOUGHT, ANSWER = "frame question", "frame thought", "frame answer"
ASKED = {"role": "user", "content": QUESTION}


def read_frame(http: httpx.Client, base_url: str, chosen: Mapping[str, object] | None = None) -> ReplyFrame | None:
    """Ask a llama.cpp server how the model it serves writes an answer, from that model's own chat template.

    Args:
        http: The planner's client.
        base_url: The planner's endpoint on this Mac.
        chosen: What the request tells the template, such as not to think.

    Returns:
        The marks around a thought and an answer, or None when the server does not tell them.
    """
    url = base_url.removesuffix("/v1") + TEMPLATE_PATH
    answer = {"role": "assistant", "content": ANSWER}
    try:
        prompt, answered, reasoned = (_written(http, url, {**(chosen or {}), "messages": messages}) for messages in (
            [ASKED], [ASKED, answer], [ASKED, {**answer, "reasoning_content": THOUGHT}]))
    except (httpx.HTTPError, ValueError):
        return None

    return frame_between(prompt, answered, reasoned)


def frame_between(prompt: str, answered: str, reasoned: str) -> ReplyFrame | None:
    """The marks a template adds to a prompt for an answer, and for a thought and then an answer.

    A template that closes the thought in the prompt itself leaves no room for one, and none is allowed.
    """
    opens_answer, answers, _ = answered.removeprefix(prompt).partition(ANSWER)
    if not answers or not answered.startswith(prompt):
        return None

    opens_thought, thinks, after = reasoned.removeprefix(prompt).partition(THOUGHT)
    closes_thought, answers, _ = after.partition(ANSWER)
    if not (thinks and answers and reasoned.startswith(prompt)):
        return ReplyFrame(opens_answer)

    return ReplyFrame(opens_answer, opens_thought, closes_thought)


def _written(http: httpx.Client, url: str, asked: dict[str, object]) -> str:
    response = http.post(url, json=asked, timeout=TEMPLATE_TIMEOUT_IN_SECONDS).raise_for_status()
    body = response.json()
    prompt = body.get("prompt") if isinstance(body, dict) else None
    if not isinstance(prompt, str):
        raise ValueError("the server gave no prompt")

    return prompt
