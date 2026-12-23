"""Brains: whatever turns a command and a screen into action lines.

    make("auto")         the default: the local selector, or the rules alone when it is not installed
    make("openrouter")   the cloud planner alone (DeepSeek through OpenRouter), explicit opt-in
    make("local")        a llama.cpp server on this Mac, explicit
    make("mlx")          the local selector on MLX (action/mlx_selector.py): the trained
                         model in models/selector; missing local weights fail closed

Privacy does not depend on an accidental default: when the trained local selector is missing,
the default brain decides nothing (action/ruled.py). It never loads a remote base model or falls
back to OpenRouter. The cloud planner is constructed here only when its provider is named explicitly
(argument or AIRFLOW_BRAIN). The service decides separately whether what the rules leave may go to the
cloud account the person chose.
"""
from __future__ import annotations

from collections.abc import Callable

from runtime import environment


def trained() -> bool:
    """Whether the selector trained for this project is installed."""
    from runtime import models
    return models.path("selector") is not None


def _missing_local() -> Exception:
    from runtime.planner import BrainError
    return BrainError("the local selector is missing (models/selector); refusing to use the cloud "
                      "without an explicit provider (set AIRFLOW_BRAIN=local|openrouter or install the weights)")


def _chosen_name(name: str | None) -> str:
    return name or environment.variable("BRAIN") or ""


def _requires_local(explicit: str) -> bool:
    return explicit == "mlx"


def _is_automatic(explicit: str) -> bool:
    return explicit in ("", "auto")


def _require_local(explicit: str, is_trained: Callable[[], bool] | None = None) -> None:
    if not _requires_local(explicit):
        return

    check_trained = trained if is_trained is None else is_trained
    if not check_trained():
        raise _missing_local()


def require_selector(name: str | None = None, is_trained: Callable[[], bool] | None = None) -> None:
    """Raise BrainError when the chosen brain needs the local selector and its weights are missing.

    Args:
        name: The requested brain name; None reads AIRFLOW_BRAIN.
        is_trained: Whether the trained selector is installed; action.trained when None.

    Raises:
        BrainError: When the local selector is required and its trained weights are missing.
    """
    _require_local(_chosen_name(name), is_trained)


def make(name: str | None = None, is_trained: Callable[[], bool] | None = None) -> object:
    """Build the brain named by `name` or AIRFLOW_BRAIN. Named by itself, the local selector needs its weights."""
    # The local selector always decides first. What reaches the cloud, and when, is decided in
    # one place: runtime/live.py (escalation), from the service's explicit setting.
    explicit = _chosen_name(name)
    _require_local(explicit, is_trained)
    if _is_automatic(explicit) and not (trained if is_trained is None else is_trained)():
        from .ruled import RulesOnly
        return RulesOnly()
    if _is_automatic(explicit) or _requires_local(explicit):
        from .mlx_selector import MLXSelector
        return MLXSelector()          # models/selector when it exists (the trained one)

    from runtime.planner import ChatBrain
    return ChatBrain.from_env(explicit)
