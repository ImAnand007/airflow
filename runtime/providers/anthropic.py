from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from functools import cache
from typing import TYPE_CHECKING

import httpx
import yaml

from .. import local_endpoint, secrets
from ..actions import Action, LineStream
from ..axtree import ROOT
from ..completions import CUT_REPLY, MAXIMUM_REPLY_CHARACTERS, ReplyCut, StreamFailure
from ..errors import BrainError, Interrupted, api_error
from ..interruption import guarded_lines
from ..planner import Call, element_counts, pictured_frame, request_timeout, system_prompt, user_message
from ..refusals import refusal_status
from ..retrying import cut_error, lost_error, stream_error
from ..usage import ClaudeUsage
from ..usage_log import USAGE_LOG, usage_row, write_usage
from .messages import ANTHROPIC_VERSION, message_events
from .thinking import EFFORTS, Depth, thinking_fields

if TYPE_CHECKING:
    from ..axtree import Snapshot
    from ..conversation import Conversation

KEY = "ANTHROPIC_API_KEY"
MESSAGES_PATH = "/v1/messages"
REFUSAL = "refusal"
CUT_REASON = "max_tokens"
UNFINISHED_LINE = "unfinished line not run"
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_MAX_TOKENS = 8000
DEFAULT_EFFORT = "low"
DEFAULT_THINKING_EFFORT = "medium"
DEFAULT_THINKING_BUDGET_IN_TOKENS = 1024
DEFAULT_BASE_URL = "https://api.anthropic.com"
DEFAULT_TIMEOUT_IN_SECONDS = 30.0
DEFAULT_FALLBACK_BETA = "server-side-fallback-2026-07-01"
DEFAULT_FALLBACK_VALUE = "default"
SETTINGS_PATH = os.path.join(ROOT, "data", "anthropic.yaml")


@cache
def _settings() -> dict[str, object]:
    with open(SETTINGS_PATH, encoding="utf-8") as stream:
        return yaml.safe_load(stream) or {}


def _setting(name: str, fallback: object) -> object:
    value = _settings().get(name)
    return fallback if value is None else value


def _effort(name: str, fallback: str) -> str:
    effort = str(_setting(name, fallback))
    if effort not in EFFORTS:
        raise BrainError(f"unknown anthropic effort {effort!r}; known: {', '.join(EFFORTS)}")

    return effort


def _depth() -> Depth:
    return Depth(_effort("effort", DEFAULT_EFFORT), _effort("thinking_effort", DEFAULT_THINKING_EFFORT),
                 int(_setting("thinking_budget", DEFAULT_THINKING_BUDGET_IN_TOKENS)))


def _fallback_enabled() -> bool:
    return bool(_setting("fallback", True))


def _body(call: Call, system: str, messages: list[dict], is_thinking: bool) -> dict[str, object]:
    body: dict[str, object] = {
        "model": call.model,
        "max_tokens": int(_setting("max_tokens", DEFAULT_MAX_TOKENS)),
        "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        "messages": messages,
        "stream": True,
        **thinking_fields(call.model, _depth(), is_thinking),
    }
    if _fallback_enabled():
        body["fallbacks"] = str(_setting("fallback_value", DEFAULT_FALLBACK_VALUE))

    return body


def _headers(api_key: str) -> dict[str, str]:
    headers = {"x-api-key": api_key, "anthropic-version": str(_setting("api_version", ANTHROPIC_VERSION)),
               "content-type": "application/json"}
    if _fallback_enabled():
        headers["anthropic-beta"] = str(_setting("fallback_beta", DEFAULT_FALLBACK_BETA))

    return headers


def _instructions_and_messages(messages: list[dict]) -> tuple[str, list[dict]]:
    """The instructions of an exchange as its own system field, and the rounds that follow."""
    if messages and messages[0].get("role") == "system":
        return str(messages[0].get("content") or ""), messages[1:]

    return "", messages


def _image_block(data_url: str) -> dict[str, object]:
    header, separator, encoded = data_url.partition(",")
    if not separator or not encoded or not header.startswith("data:"):
        raise BrainError("the picture is not a base64 data URL")
    media_type = header[len("data:"):].removesuffix(";base64")

    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": encoded}}


def _with_picture(messages: list[dict], picture: str) -> list[dict]:
    content = [_image_block(picture), {"type": "text", "text": messages[-1]["content"]}]

    return [*messages[:-1], {"role": "user", "content": content}]


def _elapsed(started: float) -> float:
    return round((time.perf_counter() - started) * 1e3, 1)


class AnthropicBrain:
    cloud = True
    provider = "anthropic"
    route: str = ""
    selected_model: str | None = None
    escalated: str | None = None
    limited_reasoning: bool = False
    guard: Callable[[], None] | None = None

    def __init__(self, model: str | None = None, api_key: str | None = None,
                 http: httpx.Client | None = None) -> None:
        """The planner over the Claude Messages API, on the key of this Mac when none is given."""
        from ..fast import config
        self.model = model or str(_setting("model", DEFAULT_MODEL))
        self.sees_content = str(config().get("cloud_sees", "content")) == "content"
        self.api_key = api_key or secrets.get(KEY)
        if not self.api_key:
            raise BrainError(f"{KEY} is not set")
        self.base_url = str(_setting("base_url", DEFAULT_BASE_URL)).rstrip("/")
        timeout = request_timeout(self.provider, float(_setting("timeout_s", DEFAULT_TIMEOUT_IN_SECONDS)))
        self.http = http if http is not None else local_endpoint.make_http_client(timeout, self.cloud, httpx.Client)
        self.log_usage = True
        self.last = Call()
        self.vault = None
        self.origin: Snapshot | None = None

    def warm(self) -> None:
        """Open the connection before the first request needs it, with no key and no body. Never raises."""
        try:
            self.http.get(self.base_url)
        except httpx.HTTPError:
            return

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: Conversation | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        """Stream the actions of one reply as its lines complete, like the chat planner.
        picture: a data URL of what is in front, for the one turn that has to see it.
        system: the instructions of that turn when they are not the planner's own."""
        call = self.last = Call(provider=self.provider, model=self.selected_model or self.model, route=self.route,
                                has_picture=bool(picture))
        private = self.cloud and not self.sees_content
        pictured = pictured_frame(snap, picture)
        if conversation is not None and system is None:
            rounds = conversation.ask(lang, transcript, snap, history, notes, private=private, values=True,
                                      vault=self.vault, cloud=self.cloud, pictured=pictured, origin=self.origin)
            system_text, messages = _instructions_and_messages(rounds)
        else:
            system_text = system if system is not None else system_prompt()
            messages = [{"role": "user", "content": user_message(lang, transcript, snap, history, private=private,
                                                                 notes=notes, values=True, vault=self.vault,
                                                                 cloud=self.cloud, pictured=pictured,
                                                                 origin=self.origin)}]
        call.elements_sent, call.elements_dropped = element_counts(snap, private, pictured, transcript)
        if picture:
            messages = _with_picture(messages, picture)

        yield from self._stream(call, system_text, messages, lang, conversation)

    def _stream(self, call: Call, system: str, messages: list[dict], lang: str,
                conversation: Conversation | None) -> Iterator[Action]:
        started = time.perf_counter()
        stream = LineStream()
        call.errors = stream.errors
        usage = ClaudeUsage(call)
        stop_reason = ""
        interrupted = False
        delivered: list[str] = []
        try:
            body = _body(call, system, messages, self.limited_reasoning)
            with self.http.stream("POST", self.base_url + MESSAGES_PATH, json=body,
                                  headers=_headers(self.api_key)) as response:
                if response.status_code != 200:
                    raise api_error(f"anthropic HTTP {response.status_code}", refusal_status(response), is_uncharged=True)
                lines = response.iter_lines()
                if self.guard is not None:
                    lines = guarded_lines(lines, self.guard)
                for event in message_events(lines):
                    usage.update(event.usage)
                    stop_reason = event.stop_reason or stop_reason
                    if stop_reason and event.text:
                        raise StreamFailure()
                    if not event.text:
                        continue
                    if len(call.text) + len(event.text) > MAXIMUM_REPLY_CHARACTERS:
                        raise StreamFailure()
                    call.text += event.text
                    if call.ms_first_token is None:
                        call.ms_first_token = _elapsed(started)
                    actions = stream.feed(event.text)
                    if actions and call.ms_first_line is None:
                        call.ms_first_line = _elapsed(started)
                    yield from _recorded(actions, conversation, delivered)
            if stop_reason == REFUSAL:
                raise BrainError("anthropic refused the request")
            yield from _recorded(self._ending(call, stream, stop_reason), conversation, delivered)
        except ReplyCut as cut:
            raise cut_error(cut, f"{self.provider}: {CUT_REPLY}") from None
        except StreamFailure as failure:
            raise stream_error(failure, "anthropic stream failed") from None
        except httpx.HTTPError as error:
            raise lost_error(error, self.provider, call) from None
        except Interrupted:
            interrupted = True
            raise
        except GeneratorExit:
            interrupted = True
            self._keep_partial(conversation, delivered)
            raise
        finally:
            call.ms_total = _elapsed(started)
            if conversation is not None and call.text and not interrupted:
                conversation.answered(call.text)
            if self.log_usage:
                write_usage(USAGE_LOG, usage_row(call, lang, self.cloud))

    @staticmethod
    def _ending(call: Call, stream: LineStream, stop_reason: str) -> list[Action]:
        """The last line, which is only run when the model finished its own reply."""
        call.cut = stop_reason == CUT_REASON or not stop_reason
        if not call.cut:
            return stream.finish()
        if call.ms_first_line is None:
            raise ReplyCut(is_lost=not stop_reason)
        if stream.buf.strip():
            stream.errors.append(UNFINISHED_LINE)

        return []

    def _keep_partial(self, conversation: Conversation | None, delivered: list[str]) -> None:
        """Keep the lines that did run in an exchange that was stopped mid-reply."""
        if conversation is None or not delivered:
            return
        try:
            if self.guard is not None:
                self.guard()
            conversation.answered("\n".join(delivered))
        except Interrupted:
            return


def _recorded(actions: list[Action], conversation: Conversation | None,
              delivered: list[str]) -> Iterator[Action]:
    """Yield the actions of a line, remembering their text when the exchange is kept."""
    for action in actions:
        if conversation is not None:
            delivered.append(action.line())
        yield action
