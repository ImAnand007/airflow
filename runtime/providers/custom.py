from __future__ import annotations

import json
from dataclasses import dataclass

from .. import environment

BASE_URL_KEY = "custom_base_url"
MODEL_KEY = "custom_model"
_SCHEMES = ("http://", "https://")
_BASE_URL_ERROR = "the custom endpoint needs a base URL in the settings"


@dataclass(frozen=True)
class CustomEndpoint:
    base_url: str
    model: str


def read_custom_endpoint() -> CustomEndpoint:
    """The user's own OpenAI-compatible endpoint, read from the settings or the environment.

    Raises:
        ValueError: When there is no base URL or it is not an HTTP(S) address.
    """
    base_url = (_variable("BASE_URL") or _setting(BASE_URL_KEY) or "").strip()
    if not base_url.startswith(_SCHEMES):
        raise ValueError(_BASE_URL_ERROR)

    return CustomEndpoint(base_url.rstrip("/"), (_variable("MODEL") or _setting(MODEL_KEY) or "").strip())


def _variable(name: str) -> str:
    return environment.variable(name) or ""


def _setting(name: str) -> str:
    from ..activation import settings_path

    try:
        with open(settings_path(), encoding="utf-8") as file:
            settings = json.load(file)
    except (OSError, ValueError):
        return ""

    value = settings.get(name) if isinstance(settings, dict) else None

    return value if isinstance(value, str) else ""
