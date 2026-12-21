from __future__ import annotations

import base64
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import yaml

from ..lang import ROOT
from . import openaiwire
from .schema import SessionSetup, ToolSpec

PCM16_FORMAT = "pcm16"
IMAGE_URL_PREFIX = "data:image/jpeg;base64,"
MODEL_PARAMETER = "model"


@dataclass(frozen=True)
class Settings:
    model: str
    voice: str
    transcription_model: str
    input_rate: int
    output_rate: int


@cache
def settings() -> Settings:
    """Load the shipped OpenAI realtime configuration."""
    data = yaml.safe_load(Path(ROOT, "data", "realtimeopenai.yaml").read_text(encoding="utf-8"))
    return Settings(
        model=str(data.get("model") or ""),
        voice=str(data.get("voice") or ""),
        transcription_model=str(data.get("transcription_model") or ""),
        input_rate=int(data["input_rate"]),
        output_rate=int(data["output_rate"]),
    )


def session_update(setup: SessionSetup, configuration: Settings) -> dict[str, object]:
    """Build the session.update event with the configured voice, formats and tools."""
    session: dict[str, object] = {
        openaiwire.INSTRUCTIONS_KEY: setup.instructions,
        openaiwire.TOOLS_KEY: [tool_spec(tool) for tool in setup.tools],
        openaiwire.VOICE_KEY: configuration.voice,
        openaiwire.INPUT_AUDIO_FORMAT_KEY: PCM16_FORMAT,
        openaiwire.OUTPUT_AUDIO_FORMAT_KEY: PCM16_FORMAT,
        openaiwire.TURN_DETECTION_KEY: {openaiwire.EVENT_TYPE_KEY: openaiwire.SERVER_VAD},
    }

    if configuration.transcription_model:
        session[openaiwire.TRANSCRIPTION_KEY] = {MODEL_PARAMETER: configuration.transcription_model}

    return openaiwire.client_event(openaiwire.SESSION_UPDATE, session=session)


def tool_spec(tool: ToolSpec) -> dict[str, object]:
    """Build one function tool entry for session.update."""
    return openaiwire.client_event(openaiwire.FUNCTION_TOOL, name=tool.name,
                                   description=tool.description, parameters=tool.parameters)


def encode(payload: bytes) -> str:
    """Encode binary payloads as base64 text for the wire."""
    return base64.b64encode(payload).decode("ascii")
