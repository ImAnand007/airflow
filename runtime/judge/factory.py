from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING

import httpx

from .. import local_endpoint, secrets
from ..providers import registry
from .chain import FallbackJudge
from .client import ChatEndpoint, chat_completer
from .local import LocalJudge
from .schema import Judge
from .settings import JudgeSettings
from .structured import StructuredJudge

if TYPE_CHECKING:
    from ..planner import ChatBrain
    from ..providers.anthropic import AnthropicBrain

DEFAULT_TIMEOUT_IN_SECONDS = 30.0
KeyLookup = Callable[[str], str | None]


def build(settings: JudgeSettings, planner: object | None, *,
          http: httpx.Client | None = None, key_lookup: KeyLookup | None = None) -> Judge:
    """Build the judge for this planner, with the local judge as its fallback.

    A planner that sees content is asked with its own endpoint, or with the vendor of a
    `vendor:model` judge model; anything else, including a planner that sees only controls and a
    disabled judge, stays entirely local.
    """
    fallback = LocalJudge()
    if not settings.enabled:
        return fallback

    primary = _model_judge(settings, planner, http, key_lookup or secrets.get)
    if primary is None:
        return fallback

    return FallbackJudge(primary=primary, fallback=fallback, clock=time.monotonic)


def _model_judge(settings: JudgeSettings, planner: object | None, http: httpx.Client | None,
                 key_lookup: KeyLookup) -> StructuredJudge | None:
    viewer = _content_brain(planner)
    if viewer is None:
        return None

    choice = _spec_choice(settings.model)
    if choice is not None:
        return _spec_judge(choice, http, key_lookup)

    return _planner_judge(settings, planner, viewer)


def _planner_judge(settings: JudgeSettings, planner: object | None,
                   viewer: ChatBrain | AnthropicBrain) -> StructuredJudge:
    model = settings.model or _fast_model(planner) or viewer.model
    if _native_brain(planner) is not None:
        from .messages import messages_completer
        complete = messages_completer(viewer.base_url, viewer.api_key, model, viewer.http)
    else:
        endpoint = ChatEndpoint(provider=viewer.provider, base_url=viewer.base_url, model=model,
                                api_key=viewer.api_key)
        complete = chat_completer(endpoint, viewer.http)

    return StructuredJudge(complete=complete, name=viewer.provider)


def _spec_judge(choice: registry.Choice, http: httpx.Client | None,
                key_lookup: KeyLookup) -> StructuredJudge | None:
    vendor = choice.vendor
    api_key = key_lookup(vendor.key_env) if vendor.key_env is not None else None
    if vendor.cloud and not api_key:
        return None

    base_url = None if vendor.wire == "anthropic" else _vendor_base_url(vendor)
    if vendor.wire != "anthropic" and base_url is None:
        return None

    client = http if http is not None else _client_for(vendor)
    if vendor.wire == "anthropic":
        from .messages import messages_completer
        complete = messages_completer(None, api_key, choice.model, client)
    else:
        endpoint = ChatEndpoint(provider=vendor.name, base_url=base_url, model=choice.model,
                                api_key=api_key)
        complete = chat_completer(endpoint, client)

    return StructuredJudge(complete=complete, name=vendor.name)


def _spec_choice(text: str) -> registry.Choice | None:
    if ":" not in text:
        return None
    try:
        return registry.choice(text)
    except ValueError:
        return None


def _vendor_base_url(vendor: registry.Vendor) -> str | None:
    if not vendor.reads_endpoint_from_settings:
        return vendor.base_url
    from ..providers.custom import read_custom_endpoint
    try:
        return read_custom_endpoint().base_url
    except ValueError:
        return None


def _client_for(vendor: registry.Vendor) -> httpx.Client:
    return local_endpoint.make_http_client(DEFAULT_TIMEOUT_IN_SECONDS, vendor.cloud, httpx.Client)


def _content_brain(planner: object | None) -> ChatBrain | AnthropicBrain | None:
    chat = _chat_brain(planner)
    if chat is not None:
        return chat if chat.sees_content else None

    native = _native_brain(planner)
    if native is not None and native.sees_content:
        return native

    return None


def _chat_brain(planner: object | None) -> ChatBrain | None:
    from ..planner import ChatBrain

    brain = _primary(planner)

    return brain if isinstance(brain, ChatBrain) else None


def _native_brain(planner: object | None) -> AnthropicBrain | None:
    from ..providers.anthropic import AnthropicBrain

    brain = _primary(planner)

    return brain if isinstance(brain, AnthropicBrain) else None


def _primary(planner: object | None) -> object | None:
    """The brain a routed planner sends its own requests through, else the planner itself."""
    return getattr(planner, "primary", planner)


def _fast_model(planner: object | None) -> str | None:
    """The fast model of a routed chat planner's account: the judge answers within a time limit."""
    policy = getattr(getattr(planner, "controls", None), "policy", None)
    if policy is None or _chat_brain(planner) is None:
        return None

    from ..intelligence.catalog import FAST
    from ..intelligence.policy import tier_model

    return tier_model(policy.primary, FAST)
