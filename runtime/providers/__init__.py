from __future__ import annotations

import shutil
from typing import TYPE_CHECKING, Callable

from . import registry as directory
from . import spec

if TYPE_CHECKING:
    from .base import Provider
    from .process import Runner

# The order `auto` picks in, fastest first as measured on this Mac on 17 Dec 2026: the stored key
# path answers with its first action line in about 0.55 s (runtime/planner.py), claude (sonnet, low
# effort) in about 2.7 s (median of 9 runs), codex (gpt-reserve, low effort) in about 5.6 s (median
# of 4).
AUTO_ORDER = ("key", "claude", "chatgpt")


def providers(which: Callable[..., str | None] | None = None,
              runner: Runner | None = None) -> dict[str, Provider]:
    """Build the supported account registry without opening connections."""
    from .catalogue import settings_for
    from .chatgpt import ChatGptProvider
    from .claude import ClaudeProvider
    from .generic import ChatProvider
    from .process import subprocess_runner

    chosen_which = shutil.which if which is None else which
    chosen_runner = subprocess_runner if runner is None else runner
    built: dict[str, Provider] = {vendor.account: ChatProvider(vendor) for vendor in directory.vendors()}
    built["claude"] = ClaudeProvider(settings_for("claude"), which=chosen_which, runner=chosen_runner)
    built["chatgpt"] = ChatGptProvider(settings_for("chatgpt"), which=chosen_which, runner=chosen_runner)

    return built


def usable(registry: dict[str, Provider] | None = None) -> dict[str, bool]:
    """Which providers can be used on this machine right now."""
    chosen = providers() if registry is None else registry

    return {name: provider.usable() for name, provider in chosen.items()}


def choose(account: str, registry: dict[str, Provider] | None = None) -> Provider | None:
    """Resolve the account or `vendor:model` spec without an implicit switch to a paid gateway.

    `auto` takes the first usable of AUTO_ORDER. A named account is returned as it is, so a
    provider that cannot be built reports its own reason; "none", an unknown name and an
    unknown vendor give None.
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

    wanted = _named(account)
    if wanted is None:
        return chosen.get(account)

    provider = _lookup(chosen, wanted.vendor)
    if provider is None or wanted.model is None:
        return provider

    select = getattr(provider, "with_model", None)
    if select is None:
        from ..planner import BrainError

        raise BrainError("The selected provider does not support model selection")

    return select(wanted.model)


def _named(account: str) -> spec.Spec | None:
    try:
        return spec.parse(account)
    except ValueError:
        return None


def _lookup(chosen: dict[str, Provider], vendor: str) -> Provider | None:
    if vendor in chosen:
        return chosen[vendor]

    known = directory.vendor_for(vendor)

    return chosen.get(known.account) if known is not None else None
