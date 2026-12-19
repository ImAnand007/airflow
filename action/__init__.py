"""Brains: whatever turns a command and a screen into action lines.

    make("auto")         the default: the local selector; missing local weights fail closed
    make("openrouter")   the cloud planner alone (DeepSeek through OpenRouter), explicit opt-in
    make("local")        a llama.cpp server on this Mac, explicit
    make("mlx")          the local selector on MLX (action/mlx_selector.py): the trained
                         model in models/selector

Privacy does not depend on an accidental default: when the trained local selector is missing,
make() raises BrainError instead of loading a remote base model or falling back to OpenRouter.
The cloud planner is constructed only when its provider is named explicitly (argument or
FREEFALL_BRAIN). The service decides separately whether automatic escalation to the cloud was
explicitly opted in and the local selector is installed.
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
                      "without an explicit provider (set FREEFALL_BRAIN=local|openrouter or install the weights)")


def _chosen_name(name: str | None) -> str:
    return name or environment.variable("BRAIN") or ""


def _requires_local(explicit: str) -> bool:
    return explicit in ("", "auto", "mlx")


def _require_local(explicit: str, is_trained: Callable[[], bool] | None = None) -> None:
    if not _requires_local(explicit):
        return

    check_trained = trained if is_trained is None else is_trained
    if not check_trained():
        raise _missing_local()


def require_selector(name: str | None = None, is_trained: Callable[[], bool] | None = None) -> None:
    """Raise BrainError when the chosen brain needs the local selector and its weights are missing.

    Args:
        name: The requested brain name; None reads FREEFALL_BRAIN.
        is_trained: Whether the trained selector is installed; action.trained when None.

    Raises:
        BrainError: When the local selector is required and its trained weights are missing.
    """
    _require_local(_chosen_name(name), is_trained)


def make(name: str | None = None, is_trained: Callable[[], bool] | None = None) -> object:
    """Build the brain named by `name` or FREEFALL_BRAIN, failing closed when its weights are missing."""
    # The local selector always decides first. What reaches the cloud, and when, is decided in
    # one place: runtime/live.py (escalation), from the service's explicit setting.
    explicit = _chosen_name(name)
    _require_local(explicit, is_trained)
    if _requires_local(explicit):
        from .mlx_selector import MLXSelector
        return MLXSelector()          # models/selector when it exists (the trained one)

    from runtime.planner import ChatBrain
    return ChatBrain.from_env(explicit)
