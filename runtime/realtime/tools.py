from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path

from . import settings
from .schema import RealtimeError, SessionSetup, ToolSpec

INSTRUCTIONS_PATH = Path(__file__).resolve().parents[2] / "data" / "prompts" / "realtime.txt"


@lru_cache(maxsize=1)
def instructions() -> str:
    """The realtime system instructions (data/prompts/realtime.txt), read once."""
    return INSTRUCTIONS_PATH.read_text(encoding="utf-8").strip()


def table() -> tuple[ToolSpec, ...]:
    """The tool table the model is given, from data/prompts/realtime.yaml."""
    tools = settings.document().get("tools") or {}
    if not isinstance(tools, Mapping):
        raise RealtimeError("the realtime tool table is not a mapping")

    return tuple(_spec(str(name), body) for name, body in tools.items())


def _spec(name: str, body: object) -> ToolSpec:
    if not isinstance(body, Mapping):
        raise RealtimeError(f"the tool {name!r} has no body")
    parameters = body.get("parameters")
    if not isinstance(parameters, Mapping):
        raise RealtimeError(f"the tool {name!r} has no parameters")

    return ToolSpec(name=name, description=str(body.get("description") or ""), parameters=parameters)


def setup(language: str = "") -> SessionSetup:
    """The session a backend is opened with: the instructions and the tool table."""
    return SessionSetup(instructions=instructions(), tools=table(), language=language)
