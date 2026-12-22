from __future__ import annotations

from dataclasses import dataclass

from . import registry
from .schema import Thinking

EFFORTS = ("low", "medium", "high", "xhigh", "max")
EFFORTS_THAT_ALWAYS_THINK = frozenset({"xhigh", "max"})     # turning thinking off is refused with these
OFF_FORMS = frozenset({Thinking.DISABLED, Thinking.BETWEEN_TOOLS})


@dataclass(frozen=True)
class Depth:
    effort: str
    thinking_effort: str
    budget_in_tokens: int


def thinking_fields(model: str, depth: Depth, is_called_for: bool) -> dict[str, object]:
    """The Messages API fields that make this model think on a turn that needs it, and answer quickly on the rest."""
    quirk = registry.quirk_for(model)
    thinking = quirk.thinking if quirk is not None else Thinking.EFFORT
    if thinking is Thinking.BUDGET:
        return _budget(depth) if is_called_for else {}

    effort = max(depth.effort, depth.thinking_effort, key=EFFORTS.index) if is_called_for else depth.effort
    fields: dict[str, object] = {"output_config": {"effort": effort}}
    if _is_said(thinking, effort, is_called_for):
        fields["thinking"] = {"type": thinking.value}

    return fields


def _is_said(thinking: Thinking, effort: str, is_called_for: bool) -> bool:
    """Whether the family has to be told: a model that thinks by default is only told when to stop."""
    if is_called_for:
        return thinking is Thinking.ADAPTIVE

    return thinking in OFF_FORMS and effort not in EFFORTS_THAT_ALWAYS_THINK


def _budget(depth: Depth) -> dict[str, object]:
    return {"thinking": {"type": "enabled", "budget_tokens": depth.budget_in_tokens}}
