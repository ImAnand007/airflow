from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import httpx

from . import environment, local_endpoint, localrequest, messageparts, model_options, pointscale, retrying
from . import streamend, unsettled
from .actions import Action
from .axtree import Snapshot
from .completions import CUT_REPLY, ReplyCut, StreamFailure, actions_from_stream
from .errors import BrainError, Interrupted
from .interruption import guarded_lines
from .prompt import LOOK_LINE as LOOK_LINE, _read_prompt_file as _read_prompt_file
from .prompt import system_prompt
from .providers import registry as provider_directory
from .request import element_counts as element_counts, pictured_frame as pictured_frame
from .request import screen_text as screen_text, standing_message, task_screen_text as task_screen_text
from .request import task_selection as task_selection, user_message as user_message
from .usage_log import USAGE_LOG, Trace, usage_row, write_usage

if TYPE_CHECKING:
    from .conversation import Conversation

PROVIDERS = {
    vendor.name: {"base_url": vendor.base_url, "model": vendor.default_model,
                  "key_env": vendor.key_env, "cloud": vendor.cloud, "silence": vendor.silence_in_seconds}
    for vendor in provider_directory.vendors()
}
LATENCY_ROUTING = "latency"
CONNECT_TIMEOUT_IN_SECONDS = 3.0     # a connection takes 0.04 s; one that hangs is lost and is worth trying again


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
    is_whole: bool = False            # the last request's reply reached its own end
    unsettled: list[unsettled.Ceiling] = field(default_factory=list)     # requests whose cost never came
    cut: bool = False                 # the reply ended before the model did: its unfinished last line was not run


def request_timeout(provider: str, timeout: float) -> httpx.Timeout:
    """When a request counts as lost: a connection that hangs, or a stream silent for longer than its vendor's."""
    silence = PROVIDERS[provider]["silence"] or timeout
    return httpx.Timeout(timeout, read=silence, connect=CONNECT_TIMEOUT_IN_SECONDS)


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
        self.is_latency_routed = (self._is_default_openrouter()
                                  and (selected_routing or "").strip().lower() == LATENCY_ROUTING)
        from . import secrets
        self.api_key = api_key or (secrets.get(p["key_env"]) if p["key_env"] else None)
        if p["key_env"] and not self.api_key:
            raise BrainError(f"{p['key_env']} is not set")
        self.temperature, self.max_tokens = temperature, max_tokens
        self.http = local_endpoint.make_http_client(request_timeout(provider, timeout), self.cloud, httpx.Client)
        self.log_usage: bool = True
        self.last = Call()
        self.vault = None                # the user's own data and this utterance's secrets, when there are any
        self.origin: Snapshot | None = None   # the window the request started in (runtime/live.py: pre_snap)

    def configure_latency_routing(self, is_enabled: bool) -> None:
        """Apply the saved preference unless AIRFLOW_ROUTING is set."""
        if environment.variable("ROUTING") is not None:
            return

        self.is_latency_routed = self._is_default_openrouter() and is_enabled

    def _is_default_openrouter(self) -> bool:
        return self.provider == "openrouter" and self.base_url == PROVIDERS["openrouter"]["base_url"]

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
            raise BrainError("no brain provider configured; set AIRFLOW_BRAIN=local (local server) or "
                             "AIRFLOW_BRAIN=openrouter (explicit cloud opt-in)")
        try:
            wanted = provider_directory.choice(said)
        except ValueError:
            raise BrainError(f"unknown brain provider {said!r}") from None
        base_url = environment.variable("BASE_URL") or None
        if wanted.vendor.reads_endpoint_from_settings and base_url is None:
            raise BrainError(f"the {wanted.vendor.account} planner needs AIRFLOW_BASE_URL")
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
            is_cached = model_options.caches_system(self.provider, model)
            standing = standing_message(notes, vault, self.origin, private) if is_cached else ""
            request = user_message(lang, transcript, snap, history, private=private, notes=notes, values=True, vault=vault,
                                   cloud=self.cloud, pictured=pictured, origin=self.origin, tells_standing=not standing)
            messages = [{"role": "system", "content": system if system is not None else system_prompt()},
                        {"role": "user", "content": messageparts.with_standing(standing, request)}]
        call.elements_sent, call.elements_dropped = element_counts(snap, private, pictured, transcript)
        if picture:
            messages = messageparts.with_picture(messages, picture)
        lines = self._stream(call, retrying.Attempt(messages, lang), conversation)
        yield from pointscale.in_points(lines, model, snap, picture)

    def _stream(self, call: Call, attempt: retrying.Attempt,
                conversation: Conversation | None) -> Iterator[Action]:
        """Stream this turn's lines, giving one refusal and one cut a single retry each."""
        t0 = time.perf_counter()
        interrupted = False
        delivered: list[str] = []
        try:
            for action in self._lines(call, attempt, delivered):
                yield action
        except Interrupted:
            interrupted = True
            raise
        except GeneratorExit:
            interrupted = True
            self._answer_after_close(conversation, delivered)
            raise
        finally:
            call.ms_total = round((time.perf_counter() - t0) * 1e3, 1)
            if conversation is not None and call.text and not interrupted:
                conversation.answered(call.text)
            if self.log_usage:
                self._log(call, attempt.lang)

    def _lines(self, call: Call, attempt: retrying.Attempt, delivered: list[str]) -> Iterator[Action]:
        """Yield this turn's lines, retrying once where the provider allows it."""
        while True:
            body = self._body(call, attempt)
            spent = unsettled.open_request(call, body)
            try:
                for action in self._one_try(call, attempt, body):
                    delivered.append(action.line())
                    yield action
                return
            except ReplyCut as cut:
                another = retrying.after_cut(cut, body, attempt)
                if another is None:
                    raise retrying.cut_error(cut, f"{self.provider}: {CUT_REPLY}") from None
                call.text, attempt = "", another
            except retrying.Refused as refused:
                attempt = retrying.next_attempt(call, attempt, refused)
            finally:
                unsettled.close_request(call, spent)

    def _body(self, call: Call, attempt: retrying.Attempt) -> dict[str, object]:
        """The request body for one attempt, with the room that attempt is allowed."""
        request = model_options.ChatRequest(
            provider=self.provider, model=call.model, messages=attempt.messages, temperature=self.temperature,
            max_tokens=attempt.maximum_tokens or self.max_tokens,
            limited_reasoning=(self.limited_reasoning and not attempt.leaves_thought_out
                               or attempt.reasoning_error is not None),
            is_latency_routed=(self.is_latency_routed
                               or call.route == model_options.LIVE_ROUTE and self._is_default_openrouter()))
        body = model_options.chat_body(request, self.reasoning_memory)
        body = localrequest.fitted(body, self, was_refused_picture=attempt.dropped_picture)
        call.effective_route = model_options.effective_route(self.provider, body)

        return body

    def _one_try(self, call: Call, attempt: retrying.Attempt, body: dict[str, object]) -> Iterator[Action]:
        """Send one request and yield its lines, raising the refusal it met instead of retrying."""
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.guard is not None:
            self.guard()
        t0 = time.perf_counter()
        trace = Trace.start(body["messages"])
        try:
            exchange = self.http.stream("POST", self.base_url + "/chat/completions", json=body, headers=headers)
            with streamend.opened(exchange, call) as lines:
                if lines.response.status_code != 200:
                    lines.response.read()          # the retry reads its reason once the stream is closed
                    raise retrying.Refused(lines.response, body)
                if attempt.reads_no_pictures:
                    model_options.remember_text_only(self.provider, call.model)
                if attempt.remembers_reasoning:
                    model_options.remember_rejects_disabled_reasoning(self.provider, call.model, self.reasoning_memory)
                heard = lines if self.guard is None else guarded_lines(lines, self.guard)
                yield from actions_from_stream(heard, call, t0)
        except StreamFailure as failure:
            raise retrying.stream_error(failure, f"{self.provider} stream failed") from None
        except httpx.HTTPError as error:
            raise retrying.lost_error(error, self.provider, call) from None
        finally:
            trace.answer(call.text)

    def _answer_after_close(self, conversation: Conversation | None, delivered: list[str]) -> None:
        """Record the lines the caller already took when it stops reading the stream."""
        if conversation is None or not delivered:
            return

        try:
            if self.guard is not None:
                self.guard()
            conversation.answered("\n".join(delivered))
        except Interrupted:
            return

    def _log(self, call: Call, lang: str, path: str | None = None) -> None:
        write_usage(path or USAGE_LOG, usage_row(call, lang, self.cloud))
