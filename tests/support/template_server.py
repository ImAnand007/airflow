from __future__ import annotations

import json
from collections.abc import Callable

import httpx

from runtime.replyframe import TEMPLATE_PATH

STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'
Message = dict[str, str]
Render = Callable[[list[Message]], str]


def streamed(*pieces: str) -> httpx.Response:
    """A whole reply that arrives in these pieces."""
    events = [{"choices": [{"delta": {"content": piece}}]} for piece in pieces]

    return httpx.Response(200, text="".join(f"data: {json.dumps(event)}\n\n" for event in events) + "data: [DONE]\n\n")


def with_channels(messages: list[Message]) -> str:
    """A template that names a channel in every message and leaves the reply for the model to open."""
    written = [f"<|{message['role']}|><|text|>{message['content']}<|end|>" for message in messages
               if message["role"] != "assistant"]
    for message in messages:
        if message["role"] == "assistant":
            thought = message.get("reasoning_content")
            written.append(f"<|model|><|thought|>{thought}<|end|>" if thought else "")
            written.append(f"<|model|><|text|>{message['content']}")

    return "".join(written)


def with_tags(messages: list[Message]) -> str:
    """A template that opens the thought itself and closes it with a tag."""
    asked = "".join(f"[{message['role']}]{message['content']}\n" for message in messages
                    if message["role"] != "assistant")
    said = "".join(f"\n{message.get('reasoning_content', '')}\n</thought>\n\n{message['content']}"
                   for message in messages if message["role"] == "assistant")

    return f"{asked}[assistant]<thought>{said}"


def without_thought(messages: list[Message]) -> str:
    """A template that has no place for a thought."""
    asked = "".join(f"[{message['role']}]{message['content']}\n" for message in messages
                    if message["role"] != "assistant")

    return asked + "[assistant]" + "".join(message["content"] for message in messages
                                           if message["role"] == "assistant")


def does_not_know_templates(request: httpx.Request) -> httpx.Response | None:
    """The answer of a server that cannot tell how its model writes, or None for any other request."""
    return httpx.Response(404) if request.url.path == TEMPLATE_PATH else None


class TemplateServer:
    def __init__(self, render: Render, replies: list[httpx.Response] | None = None) -> None:
        self.render = render
        self.replies = replies
        self.templates: list[list[Message]] = []
        self.chats: list[dict[str, object]] = []

    def client(self) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(self.respond))

    def respond(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path == TEMPLATE_PATH:
            self.templates.append(body["messages"])
            return httpx.Response(200, json={"prompt": self.render(body["messages"])})

        self.chats.append(body)

        return self.replies.pop(0) if self.replies else httpx.Response(200, text=STREAM)
