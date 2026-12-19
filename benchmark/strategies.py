from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import FLASH, Policy, read_policy
from runtime.measurement import Measurement
from runtime.metrics import Store
from runtime.planner import ChatBrain
from runtime.safety import StopFlag

_TERRA = "openai/gpt-6.1-terra"
_SONNET = "anthropic/claude-sonnet-5"
_FLASH = Policy(primary="key", allow_recovery=False)
_RECOVERY = Policy(primary="key", recovery_model="deepseek/deepseek-v4-pro")
STRATEGIES = {
    "flash": _FLASH,
    "reasoning": replace(_FLASH, reasoning=True),
    "pro": _RECOVERY,
    "terra": replace(_RECOVERY, recovery_model=_TERRA),
    "sonnet": replace(_RECOVERY, recovery_model=_SONNET),
    "gemini": replace(_RECOVERY, recovery_model="google/" + FLASH),
    "routed": replace(_RECOVERY, complex_model=_TERRA, recovery_model=_SONNET, reasoning=True),
}


def configure(strategy: str, folder: Path, stop: StopFlag) -> Controls:
    """Use the saved account's budget without changing preferences or training on evaluation cases."""
    saved = read_policy(folder / "intelligence.json")
    if saved.primary != "key":
        raise ValueError("An explicitly selected OpenRouter account is required")

    policy = replace(STRATEGIES[strategy], limit_cents=saved.limit_cents, alert_percent=saved.alert_percent)
    path = folder / "usage.sqlite3"
    return Controls(policy, Allowance(path), Measurement(Store(path)), lambda: not stop.is_set())


def planner(strategy: str, stop: StopFlag) -> VisualDispatch:
    """Require an enabled OpenRouter account and the shipped primary for paired experiments."""
    from runtime import cloud, support
    from runtime.escalation import DEFAULT_MODEL

    if not cloud.allowed() or cloud.planner_name() != "key":
        raise ValueError("The routing experiment requires OpenRouter enabled in Intelligence")

    brain = cloud.planner()
    if not isinstance(brain, ChatBrain) or brain.provider != "openrouter" or brain.model != DEFAULT_MODEL:
        raise ValueError("The routing experiment requires the default OpenRouter model")

    folder = Path(support.APPLICATION_SUPPORT).expanduser() / support.FOLDER_NAME
    return VisualDispatch(brain, configure(strategy, folder, stop))
