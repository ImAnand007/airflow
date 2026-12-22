from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from .intelligence import policy
from .providers import registry
from .providers.schema import DEFAULT_LIMIT_FIELD, LIMIT_FIELDS

NITRO_SUFFIX = ":nitro"
NITRO_ROUTING = "nitro"
DEFAULT_ROUTING = "default"
LATENCY_SORT = "latency"
LIVE_ROUTE = "live"            # a task that has to act in time: it is worth the price of the fast tier
PRIORITY_TIER = "priority"     # served first when the model has it, and by its other endpoints when it does not
REFUSAL_STATUS = 400
LOW_REASONING_EFFORT = "low"
MAXIMUM_REMEMBERED_MODELS = 256
CACHE_CONTROL = {"type": "ephemeral"}
ONLY_MARKED_BLOCKS = {"mode": "explicit"}
STATELESS_ROLES = ["system", "user"]

_TEXT_ONLY: set[tuple[str, str]] = set()


class Retry(Enum):
    NONE = "none"
    WITH_REASONING = "with_reasoning"
    WITHOUT_PICTURE = "without_picture"


@dataclass(frozen=True)
class Refusal:
    status_code: int
    body: dict[str, object]
    has_picture: bool
    has_retried_reasoning: bool
    refuses_pictures: bool = False
    refuses_no_thought: bool = False

    def retry(self) -> Retry:
        """What the next attempt should change, NONE when nothing is left to try: what keeps the
        picture is tried first, and a retry without it proves the model reads none only once it is
        accepted."""
        if self.has_picture and self.refuses_pictures:
            return Retry.WITHOUT_PICTURE
        if self.status_code != REFUSAL_STATUS:
            return Retry.NONE
        needs_reasoning = self.refuses_no_thought or is_reasoning_refusal(self.status_code, self.body)
        if needs_reasoning and not self.has_retried_reasoning:
            return Retry.WITH_REASONING
        if self.has_picture:
            return Retry.WITHOUT_PICTURE

        return Retry.NONE


class ReasoningMemory:
    def __init__(self, capacity: int = MAXIMUM_REMEMBERED_MODELS) -> None:
        self.capacity = capacity
        self._keys: dict[tuple[str, str], None] = {}

    def rejects(self, provider: str, model: str) -> bool:
        """Whether this model was seen refusing a request that disabled reasoning."""
        return self._key(provider, model) in self._keys

    def remember(self, provider: str, model: str) -> None:
        """Record the model, dropping the oldest entry once the memory is full."""
        self._keys[self._key(provider, model)] = None
        while len(self._keys) > self.capacity:
            self._keys.pop(next(iter(self._keys)))

    @staticmethod
    def _key(provider: str, model: str) -> tuple[str, str]:
        return provider, model.removesuffix(NITRO_SUFFIX)


REASONING_MEMORY = ReasoningMemory()
DISABLED_REASONING = {"enabled": False}
# Reasoning is counted against the reply's limit: measured, a four character reply cost 288 tokens with low
# effort, and a turn with a picture and reasoning ended at the limit with no line. Only a turn the policy or
# a stuck-task recovery asks to think gets this room; every other turn keeps its own smaller limit.
MAX_TOKENS_WITH_REASONING = 4096


@dataclass(frozen=True)
class ChatRequest:
    provider: str
    model: str
    messages: list[dict[str, object]]
    temperature: float
    max_tokens: int
    limited_reasoning: bool
    is_latency_routed: bool


def chat_body(request: ChatRequest, memory: ReasoningMemory | None = None) -> dict[str, object]:
    """The JSON body a chat completions request sends to this provider and model."""
    body: dict[str, object] = {
        "model": request.model,
        "stream": True,
        limit_field(request.provider): max_tokens(request, memory),
        "messages": request.messages,
    }
    if is_temperature_supported(request.model):
        body["temperature"] = request.temperature

    if request.provider != "openrouter":
        body["stream_options"] = {"include_usage": True}
        return body | without_thought(request, memory)

    body["usage"] = {"include": True}
    body["reasoning"] = reasoning(request, memory)
    if request.is_latency_routed:
        body["model"] = request.model.removesuffix(NITRO_SUFFIX) or request.model
        body["provider"] = {"sort": LATENCY_SORT}
        body["service_tier"] = PRIORITY_TIER
    if caches_system(request.provider, request.model):
        body["messages"] = cacheable_system(request.messages)
    if pays_for_unread_cache(request):
        body["prompt_cache_options"] = dict(ONLY_MARKED_BLOCKS)

    return body


def effective_route(provider: str, body: dict[str, object]) -> str:
    """Which route a body of this provider took: latency sorted, a nitro model, or the default one."""
    if provider != "openrouter":
        return DEFAULT_ROUTING

    provider_options = body.get("provider")
    if isinstance(provider_options, dict) and provider_options.get("sort") == LATENCY_SORT:
        return LATENCY_SORT

    model = body.get("model")
    if isinstance(model, str) and model.endswith(NITRO_SUFFIX):
        return NITRO_ROUTING

    return DEFAULT_ROUTING


def picture_model(provider: str, selected_model: str | None, model: str) -> str:
    """The model a turn with a picture is sent to: the routed model wins on every provider, then
    the picture model configured for OpenRouter, then the planner's own model."""
    if selected_model:
        return selected_model

    if provider != "openrouter":
        return model

    from . import look

    return look.model() or model


def supports_picture(provider: str, model: str) -> bool:
    """Whether this model may be sent a picture, including what this session learned."""
    account = _account(provider)
    if account is None:
        return False

    candidate = model.removesuffix(NITRO_SUFFIX)
    if (account, candidate) in _TEXT_ONLY:
        return False

    return policy.supports_picture(account, candidate)


def remember_text_only(provider: str, model: str) -> None:
    """Remember for this session that the model refused a picture, so it is not sent again."""
    account = _account(provider)
    if account is not None:
        _TEXT_ONLY.add((account, model.removesuffix(NITRO_SUFFIX)))


def without_picture(messages: list[dict[str, object]]) -> list[dict[str, object]]:
    """The same messages with every picture part replaced by the text that came with it."""
    return [{**message, "content": _text_of(message.get("content"))} for message in messages]


def cacheable_system(messages: list[dict[str, object]]) -> list[dict[str, object]]:
    """The messages with the stable system instructions marked as one cacheable text block."""
    if not messages or messages[0].get("role") != "system":
        return messages
    content = messages[0].get("content")
    if not isinstance(content, str):
        return messages

    block = {"type": "text", "text": content, "cache_control": CACHE_CONTROL}

    return [{**messages[0], "content": [block]}, *messages[1:]]


def caches_system(provider: str, model: str) -> bool:
    """Whether this provider and model ask for a cacheable system block, from the quirks table."""
    if provider != "openrouter":
        return False

    quirk = registry.quirk_for(model)

    return quirk is not None and quirk.cache_system


def pays_for_unread_cache(request: ChatRequest) -> bool:
    """Whether the vendor would charge for caching a message that no later request repeats."""
    quirk = registry.quirk_for(request.model)
    is_stateless = [message.get("role") for message in request.messages] == STATELESS_ROLES

    return quirk is not None and quirk.caches_unasked and is_stateless


def is_temperature_supported(model: str) -> bool:
    """Whether a request should include the temperature field, from the quirks table alone."""
    quirk = registry.quirk_for(model)

    return quirk is None or not quirk.rejects_temperature


def max_tokens(request: ChatRequest, memory: ReasoningMemory | None = None) -> int:
    """Never ask for fewer tokens than the model needs, its reasoning included."""
    quirk = registry.quirk_for(request.model)
    minimum = quirk.minimum_max_tokens if quirk is not None else 0
    if is_reasoning(request, memory):
        minimum = max(minimum, MAX_TOKENS_WITH_REASONING)

    return max(request.max_tokens, minimum)


def limit_field(provider: str) -> str:
    """The field this vendor reads the most tokens of a reply from."""
    vendor = registry.vendor_for(provider)

    return vendor.limit_field if vendor is not None else DEFAULT_LIMIT_FIELD


def reply_limit(body: dict[str, object]) -> int:
    """The most tokens this request lets the reply take, whichever field its vendor reads it from."""
    return next(int(body[field]) for field in LIMIT_FIELDS if field in body)


def is_reasoning(request: ChatRequest, memory: ReasoningMemory | None = None) -> bool:
    """Whether the model thinks before it answers: this turn asked for it, or its family always does."""
    return request.limited_reasoning or rejects_disabled_reasoning(request.provider, request.model, memory)


def reasoning(request: ChatRequest, memory: ReasoningMemory | None = None) -> dict[str, object]:
    """The reasoning options OpenRouter accepts for this model."""
    if is_reasoning(request, memory):
        return {"effort": LOW_REASONING_EFFORT}

    return dict(DISABLED_REASONING)


def without_thought(request: ChatRequest, memory: ReasoningMemory | None = None) -> dict[str, object]:
    """How this server is told that the model answers at once: nothing when it may think, or when no field says so."""
    vendor = registry.vendor_for(request.provider)
    if vendor is None or is_reasoning(request, memory):
        return {}

    return dict(vendor.without_thought)


def rejects_disabled_reasoning(provider: str, model: str, memory: ReasoningMemory | None = None) -> bool:
    """Whether the quirk table or this session says the model needs reasoning turned on."""
    quirk = registry.quirk_for(model)
    if quirk is not None and quirk.rejects_disabled_reasoning:
        return True

    return _memory(memory).rejects(provider, model)


def remember_rejects_disabled_reasoning(provider: str, model: str,
                                        memory: ReasoningMemory | None = None) -> None:
    """Remember for the life of the process that the model refused disabled reasoning."""
    _memory(memory).remember(provider, model)


def is_reasoning_refusal(status_code: int, body: dict[str, object]) -> bool:
    """Whether the vendor turned away a request that asked it to disable reasoning."""
    if status_code != REFUSAL_STATUS:
        return False

    options = body.get("reasoning")

    return isinstance(options, dict) and options.get("enabled") is False


def _memory(memory: ReasoningMemory | None) -> ReasoningMemory:
    return REASONING_MEMORY if memory is None else memory


def _account(provider: str) -> str | None:
    vendor = registry.vendor_for(provider)

    return vendor.account if vendor is not None else None


def _text_of(content: object) -> object:
    if not isinstance(content, list):
        return content

    texts = [part.get("text") for part in content if isinstance(part, dict) and part.get("type") == "text"]

    return "\n".join(text for text in texts if isinstance(text, str))
