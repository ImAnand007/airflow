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

from runtime import environment


def trained() -> bool:
    """Whether the selector trained for this project is installed."""
    from runtime import models
    return models.path("selector") is not None


def _missing_local() -> Exception:
    from runtime.planner import BrainError
    return BrainError("the local selector is missing (models/selector); refusing to use the cloud "
                      "without an explicit provider (set FREEFALL_BRAIN=local|openrouter or install the weights)")


def make(name: str | None = None):
    # The local selector always decides first. What reaches the cloud, and when, is decided in
    # one place: runtime/live.py (escalation), from the service's explicit setting.
    explicit = name or environment.variable("BRAIN") or ""
    if explicit in ("", "auto"):
        if not trained():
            raise _missing_local()
        from .mlx_selector import MLXSelector
        return MLXSelector()          # models/selector when it exists (the trained one)
    if explicit == "mlx":
        if not trained():
            raise _missing_local()
        from .mlx_selector import MLXSelector
        return MLXSelector()
    from runtime.planner import ChatBrain
    return ChatBrain.from_env(explicit)
