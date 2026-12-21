from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import httpx

from . import environment, local_endpoint, model_options
from .actions import Action
from .axtree import Snapshot
from .completions import (CUT_REPLY, ReplyCut, StreamFailure, actions_from_stream,
                          refusal_mentions_reasoning, refusal_reason)
from .errors import BrainError, Interrupted
from .interruption import guarded_lines
from .prompt import LOOK_FIRST as LOOK_FIRST, LOOK_LINE as LOOK_LINE, _read_prompt_file as _read_prompt_file
from .prompt import system_prompt
from .providers import registry as provider_directory
from .request import element_counts as element_counts, pictured_frame as pictured_frame
from .request import screen_text as screen_text, user_message as user_message
from .usage_log import USAGE_LOG, Trace, usage_row, write_usage

if TYPE_CHECKING:
    from .conversation import Conversation

PROVIDERS = {
    vendor.name: {"base_url": vendor.base_url, "model": vendor.default_model,
                  "key_env": vendor.key_env, "cloud": vendor.cloud}
    for vendor in provider_directory.vendors()
}
LATENCY_ROUTING = "latency"


@dataclass
class Call:
    provider: str = ""
    model: str = ""
    ms_first_token: float | None = None
    ms_first_line: float | None = None
    ms_total: float = 0.0
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    elements_sent: int = 0
    elements_dropped: int = 0
    cost_usd: float | None = None
    reasoning_tokens: int | None = None
    usage_reported: bool = False
    text: str = ""
    errors: list = field(default_factory=list)
    route: str = ""
    effective_route: str = model_options.DEFAULT_ROUTING
    has_picture: bool = False
    picture_omitted: bool = False     # a picture was wanted and this model reads none: the turn went without it
    cut: bool = False                 # the reply ended before the model did: its unfinished last line was not run


@dataclass(frozen=True)
class _Attempt:
    messages: list[dict[str, object]]
    lang: str
    reasoning_error: BrainError | None = None
    dropped_picture: bool = False
    remembers_reasoning: bool = False


@dataclass(frozen=True)
class _Refused:
    response: httpx.Response
    body: dict[str, object]


class ChatBrain:
    route: str = ""
    limited_reasoning: bool = False
    selected_model: str | None = None
    guard: Callable[[], None] | None = None
    reasoning_memory: model_options.ReasoningMemory = model_options.REASONING_MEMORY

    def __init__(self, provider: str | None = None, model: str | None = None, base_url: str | None = None,
                 api_key: str | None = None, timeout: float = 30.0, temperature: float = 0.0, max_tokens: int = 700,
                 *, routing: str | None = None):
        if not provider:
            raise BrainError("no brain provider named")
        if provider not in PROVIDERS:
            raise BrainError(f"unknown provider {provider!r}; known: {sorted(PROVIDERS)}")
        p = PROVIDERS[provider]
        self.provider, self.cloud = provider, p["cloud"]
        self.model = model or (environment.variable("MODEL") if p["cloud"] else None) or p["model"]
        # Held per context so two tasks on one brain never inherit each other's upgrade
        self._escalated: ContextVar[str | None] = ContextVar("escalated_model", default=None)
        # What a cloud planner is shown of the window: "content" (its texts and rows too: without
        # them it cannot read a result, a file name or a dialog) or "controls" (only names of
        # controls). Places that belong to the person never reach it either way (runtime/session.py).
        from .fast import config
        self.sees_content = str(config().get("cloud_sees", "content")) == "content"
        self.base_url = local_endpoint.local_base_url(base_url or p["base_url"], p["cloud"], BrainError)
        selected_routing = environment.variable("ROUTING") if routing is None else routing
        self.is_latency_routed = self._is_default_openrouter() and (
            (selected_routing or "").strip().lower() == LATENCY_ROUTING
        )
        from . import secrets
        self.api_key = api_key or (secrets.get(p["key_env"]) if p["key_env"] else None)
        if p["key_env"] and not self.api_key:
            raise BrainError(f"{p['key_env']} is not set")
        self.temperature, self.max_tokens = temperature, max_tokens
        self.http = local_endpoint.make_http_client(timeout, self.cloud, httpx.Client)
        self.log_usage: bool = True
        self.last = Call()
        self.vault = None                # the user's own data and this utterance's secrets, when there are any
        self.origin: Snapshot | None = None   # the window the request started in (runtime/live.py: pre_snap)

    def configure_latency_routing(self, is_enabled: bool) -> None:
        """Apply the saved preference unless FREEFALL_ROUTING is set."""
        if environment.variable("ROUTING") is not None:
            return

        self.is_latency_routed = self._is_default_openrouter() and is_enabled

    def _is_default_openrouter(self) -> bool:
        return self.provider == "openrouter" and self.base_url == PROVIDERS["openrouter"]["base_url"]

    def _refusal(self, response: httpx.Response) -> BrainError:
        """The error for a refused request, carrying the vendor's own short reason when it has one."""
        reason = refusal_reason(response)
        suffix = f": {reason}" if reason else ""

        return BrainError(f"{self.provider} HTTP {response.status_code}{suffix}", response.status_code)

    def warm(self) -> None:
        """Open the connection to the endpoint so the first real request does not pay for it.

        A request with no body and no key: DNS, TCP and TLS are what is warmed, not the endpoint.
        Never raises: a failure here only means the first request opens the connection itself.
        """
        try:
            self.http.get(self.base_url)
        except httpx.HTTPError:
            return

    @property
    def escalated(self) -> str | None:
        """The stronger model of this task's upgrade, if any, kept out of other tasks."""
        return self._escalated.get()

    def escalate(self, model: str) -> None:
        """Plan the rest of this task on another model of the same provider.

        The endpoint, connection, limits and privacy are unchanged; a turn that carries a
        picture keeps the planner's own model.
        """
        self._escalated.set(model)

    def restore(self) -> None:
        """Go back to the planner's own model for the next task."""
        self._escalated.set(None)

    @classmethod
    def from_env(cls, provider: str | None = None) -> "ChatBrain":
        said = provider if provider is not None else environment.variable("BRAIN")
        if not said:
            raise BrainError("no brain provider configured; set FREEFALL_BRAIN=local (local server) or "
                             "FREEFALL_BRAIN=openrouter (explicit cloud opt-in)")
        try:
            wanted = provider_directory.choice(said)
        except ValueError:
            raise BrainError(f"unknown brain provider {said!r}") from None
        base_url = environment.variable("BASE_URL") or None
        if wanted.vendor.reads_endpoint_from_settings and base_url is None:
            raise BrainError(f"the {wanted.vendor.account} planner needs FREEFALL_BASE_URL")
        model = wanted.model or environment.variable("MODEL") or wanted.vendor.default_model
        if not model:
            raise BrainError(f"no model chosen for the {wanted.vendor.account} planner")

        return cls(wanted.vendor.name, model=model, base_url=base_url)

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str],
             notes: list[str] | None = None, conversation: Conversation | None = None,
             picture: str | None = None, system: str | None = None) -> Iterator[Action]:
        """Stream the brain's action lines. `self.last` holds timing and usage afterwards.
        picture: a data URL of what is in front, for the one turn that has to see it (runtime/look.py).
        A model that reads no pictures still gets the turn, with the element list and no picture.
        system: the instructions of that turn when they are not the planner's own (the short ones for
        a request that is worked on by sight alone)."""
        model = self.selected_model or self.escalated or self.model
        wanted_picture = picture is not None
        if wanted_picture:
            model = model_options.picture_model(self.provider, self.selected_model, self.model)
            picture = picture if model_options.supports_picture(self.provider, model) else None
        call = self.last = Call(provider=self.provider, model=model, route=self.route,
                                has_picture=picture is not None,
                                picture_omitted=wanted_picture and picture is None)
        private = self.cloud and not self.sees_content
        vault = getattr(self, "vault", None)
        pictured = pictured_frame(snap, picture)
        if conversation is not None and system is None:
            messages = conversation.ask(lang, transcript, snap, history, notes, private=private, values=True,
                                        vault=vault, cloud=self.cloud, pictured=pictured, origin=self.origin)
        else:
            request = user_message(lang, transcript, snap, history, private=private, notes=notes,
                                   values=True, vault=vault, cloud=self.cloud, pictured=pictured, origin=self.origin)
            messages = [{"role": "system", "content": system if system is not None else system_prompt()},
                        {"role": "user", "content": request}]
        call.elements_sent, call.elements_dropped = element_counts(snap, private, pictured)
        if picture:
            said = messages[-1]["content"]
            content = [{"type": "text", "text": said}, {"type": "image_url", "image_url": {"url": picture}}]
            messages = messages[:-1] + [{"role": "user", "content": content}]

        yield from self._stream(call, _Attempt(messages, lang), conversation)

    def _stream(self, call: Call, attempt: _Attempt, conversation: Conversation | None,
                maximum_tokens: int | None = None) -> Iterator[Action]:
        limited_reasoning = self.limited_reasoning or attempt.reasoning_error is not None
        body = model_options.chat_body(model_options.ChatRequest(
            provider=self.provider, model=call.model, messages=attempt.messages, temperature=self.temperature,
            max_tokens=maximum_tokens or self.max_tokens, limited_reasoning=limited_reasoning,
            is_latency_routed=self.is_latency_routed), self.reasoning_memory)
        call.effective_route = model_options.effective_route(self.provider, body)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        t0 = time.perf_counter()
        trace = Trace.start(body["messages"])
        interrupted = False
        retried = False
        delivered: list[str] = []
        try:
            with self.http.stream("POST", self.base_url + "/chat/completions", json=body, headers=headers) as response:
                if response.status_code != 200:
                    retried = True
                    yield from self._retry(call, attempt, _Refused(response, body))
                    return
                if attempt.dropped_picture:
                    model_options.remember_text_only(self.provider, call.model)
                if attempt.remembers_reasoning:
                    model_options.remember_rejects_disabled_reasoning(self.provider, call.model, self.reasoning_memory)
                lines = response.iter_lines()
                if self.guard is not None:
                    lines = guarded_lines(lines, self.guard)
                for action in actions_from_stream(lines, call, t0):
                    if conversation is not None:
                        delivered.append(action.line())
                    yield action
        except ReplyCut:
            if maximum_tokens is not None:
                raise BrainError(f"{self.provider}: {CUT_REPLY}") from None
            retried = True
            call.text = ""
            yield from self._stream(call, attempt, None, model_options.MAX_TOKENS_WITH_REASONING)
        except StreamFailure as failure:
            raise BrainError(f"{self.provider} stream failed", failure.status_code) from None
        except httpx.HTTPError as error:
            raise BrainError(f"{self.provider}: {type(error).__name__}") from None
        except Interrupted:
            interrupted = True
            raise
        except GeneratorExit:
            interrupted = True
            if conversation is not None and delivered:
                try:
                    if self.guard is not None:
                        self.guard()
                    conversation.answered("\n".join(delivered))
                except Interrupted:
                    return
            raise
        finally:
            call.ms_total = round((time.perf_counter() - t0) * 1e3, 1)
            if conversation is not None and call.text and not interrupted:
                conversation.answered(call.text)
            trace.answer(call.text)
            if self.log_usage and not retried:
                self._log(call, attempt.lang)

    def _retry(self, call: Call, attempt: _Attempt, refused: _Refused) -> Iterator[Action]:
        """Send the one retry a refusal allows, or raise the first refusal when none is left."""
        decision = model_options.Refusal(refused.response.status_code, refused.body, call.has_picture,
                                         attempt.reasoning_error is not None).retry()
        if decision is model_options.Retry.WITH_REASONING:
            error = self._refusal(refused.response)
            next_attempt = _Attempt(attempt.messages, attempt.lang, error, attempt.dropped_picture,
                                    refusal_mentions_reasoning(refused.response))
            yield from self._stream(call, next_attempt, None)
            return
        if decision is model_options.Retry.WITHOUT_PICTURE:
            call.has_picture = False
            call.picture_omitted = True
            next_attempt = _Attempt(model_options.without_picture(attempt.messages), attempt.lang,
                                    attempt.reasoning_error, dropped_picture=True)
            yield from self._stream(call, next_attempt, None)
            return
        if attempt.reasoning_error is not None:
            raise attempt.reasoning_error
        raise self._refusal(refused.response)

    def _log(self, call: Call, lang: str, path: str | None = None) -> None:
        write_usage(path or USAGE_LOG, usage_row(call, lang, self.cloud))
