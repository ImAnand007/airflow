from __future__ import annotations

from dataclasses import dataclass

from .errors import BrainError
from .intelligence import policy
from .providers import registry

NITRO_SUFFIX = ":nitro"
NITRO_ROUTING = "nitro"
DEFAULT_ROUTING = "default"
LATENCY_SORT = "latency"
PICTURE_REJECTION_STATUS = 400
REASONING_REFUSAL_STATUS = 400
LOW_REASONING_EFFORT = "low"
MAXIMUM_REMEMBERED_MODELS = 256
CACHE_CONTROL = {"type": "ephemeral"}

_TEXT_ONLY: set[tuple[str, str]] = set()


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
# effort, and turns with a picture ended at the limit with no line. The room is for the thought, not the reply.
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
    is_built_in_endpoint: bool


def chat_body(request: ChatRequest, memory: ReasoningMemory | None = None) -> dict[str, object]:
    """The JSON body a chat completions request sends to this provider and model."""
    body: dict[str, object] = {
        "model": request.model,
        "stream": True,
        "max_tokens": max_tokens(request.model, request.max_tokens),
        "messages": request.messages,
    }
    if is_temperature_supported(request.provider, request.model, request.is_built_in_endpoint):
        body["temperature"] = request.temperature

    if request.provider != "openrouter":
        body["stream_options"] = {"include_usage": True}
        return body

    body["usage"] = {"include": True}
    body["reasoning"] = reasoning(request, memory)
    if body["reasoning"] != DISABLED_REASONING:
        body["max_tokens"] = max(int(body["max_tokens"]), MAX_TOKENS_WITH_REASONING)
    if request.is_latency_routed:
        body["model"] = request.model.removesuffix(NITRO_SUFFIX) or request.model
        body["provider"] = {"sort": LATENCY_SORT}
    if caches_system(request.provider, request.model):
        body["messages"] = cacheable_system(request.messages)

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
    """Validate both the primary and the effective picture model before any reservation."""
    _require_vision(provider, model)
    if provider != "openrouter":
        return model

    from . import look

    effective = selected_model or look.model() or model
    if effective != model:
        _require_vision(provider, effective)

    return effective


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


def is_picture_rejection(status_code: int) -> bool:
    """Whether the vendor refused a request because of the picture alone."""
    return status_code == PICTURE_REJECTION_STATUS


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


def is_temperature_supported(provider: str, model: str, is_built_in_endpoint: bool = True) -> bool:
    """Whether a request should include the temperature field."""
    if not is_built_in_endpoint:
        return True

    vendor = registry.vendor_for(provider)
    if vendor is None or vendor.is_local:
        return True

    quirk = registry.quirk_for(model)

    return quirk is None or not quirk.rejects_temperature


def max_tokens(model: str, requested: int) -> int:
    """Never ask for fewer tokens than a model family needs, its reasoning included."""
    quirk = registry.quirk_for(model)

    return max(requested, quirk.minimum_max_tokens) if quirk is not None else requested


def reasoning(request: ChatRequest, memory: ReasoningMemory | None = None) -> dict[str, object]:
    """The reasoning options OpenRouter accepts for this model."""
    if request.limited_reasoning or rejects_disabled_reasoning(request.provider, request.model, memory):
        return {"effort": LOW_REASONING_EFFORT}

    return dict(DISABLED_REASONING)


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
    if status_code != REASONING_REFUSAL_STATUS:
        return False

    options = body.get("reasoning")

    return isinstance(options, dict) and options.get("enabled") is False


def _memory(memory: ReasoningMemory | None) -> ReasoningMemory:
    return REASONING_MEMORY if memory is None else memory


def _account(provider: str) -> str | None:
    vendor = registry.vendor_for(provider)

    return vendor.account if vendor is not None else None


def _require_vision(provider: str, model: str) -> None:
    if _account(provider) is None or supports_picture(provider, model):
        return

    raise BrainError("The selected model does not accept images")


def _text_of(content: object) -> object:
    if not isinstance(content, list):
        return content

    texts = [part.get("text") for part in content if isinstance(part, dict) and part.get("type") == "text"]

    return "\n".join(text for text in texts if isinstance(text, str))
