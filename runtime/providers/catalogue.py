from __future__ import annotations

import os
from dataclasses import dataclass

import yaml

from ..axtree import ROOT
from ..planner import BrainError

_DEFAULT_TIMEOUT_IN_SECONDS = 60.0
_CATALOGUE: dict | None = None


@dataclass(frozen=True)
class ProgramSettings:
    binary: str
    model: str
    effort: str
    timeout_in_seconds: float
    thinking_effort: str = ""


def _catalogue() -> dict:
    global _CATALOGUE
    if _CATALOGUE is None:
        with open(os.path.join(ROOT, "data", "planners.yaml"), encoding="utf-8") as file:
            _CATALOGUE = yaml.safe_load(file) or {}

    return _CATALOGUE


def settings_for(name: str) -> ProgramSettings:
    """The pinned program, model and settings of one subscription planner.

    Args:
        name: entry of data/planners.yaml ("claude", "chatgpt").

    Raises:
        BrainError: when the entry or its pinned model is missing, so no unpinned program runs.
    """
    entry = _catalogue().get(name)
    if not isinstance(entry, dict):
        raise BrainError(f"no planner program {name!r} in data/planners.yaml")
    model = str(entry.get("model") or "")
    if not model:
        raise BrainError(f"the {name!r} planner has no pinned model in data/planners.yaml")

    return ProgramSettings(
        binary=str(entry.get("binary") or name),
        model=model,
        effort=str(entry.get("effort") or ""),
        timeout_in_seconds=float(entry.get("timeout_s") or _DEFAULT_TIMEOUT_IN_SECONDS),
        thinking_effort=str(entry.get("thinking_effort") or ""),
    )
