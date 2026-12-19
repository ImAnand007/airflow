from __future__ import annotations

import shutil
from typing import Callable

from .base import Provider
from .catalogue import settings_for
from .chatgpt import ChatGptProvider
from .claude import ClaudeProvider
from .gateway import GatewayProvider
from .openrouter import OpenRouterProvider
from .process import Runner, subprocess_runner

# The order `auto` picks in, fastest first as measured on this Mac on 17 Dec 2026: the stored key
# path answers with its first action line in about 0.55 s (runtime/planner.py), claude (sonnet, low
# effort) in about 2.7 s (median of 9 runs), codex (gpt-reserve, low effort) in about 5.6 s (median
# of 4). The user only chooses the account, never the model.
AUTO_ORDER = ("key", "claude", "chatgpt")


def providers(which: Callable[..., str | None] = shutil.which,
              runner: Runner = subprocess_runner) -> dict[str, Provider]:
    """Build the supported account registry without opening connections."""
    return {
        "key": OpenRouterProvider(),
        "gemini": GatewayProvider("gemini"),
        "vercel": GatewayProvider("vercel"),
        "claude": ClaudeProvider(settings_for("claude"), which=which, runner=runner),
        "chatgpt": ChatGptProvider(settings_for("chatgpt"), which=which, runner=runner),
    }


def usable(registry: dict[str, Provider] | None = None) -> dict[str, bool]:
    """Which providers can be used on this machine right now."""
    chosen = providers() if registry is None else registry

    return {name: provider.usable() for name, provider in chosen.items()}


def choose(account: str, registry: dict[str, Provider] | None = None) -> Provider | None:
    """Resolve the account without any implicit switch to a paid gateway.

    `auto` takes the first usable of AUTO_ORDER. A named account is returned as it is, so a
    provider that cannot be built reports its own reason; "none" and an unknown name give None.
    """
    chosen = providers() if registry is None else registry
    if account == "none":
        return None
    if account == "auto":
        for name in AUTO_ORDER:
            provider = chosen.get(name)
            if provider is not None and provider.usable():
                return provider

        return None

    return chosen.get(account)
