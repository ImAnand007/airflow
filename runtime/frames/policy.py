from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import replace
from functools import lru_cache

import yaml

from ..lang import ROOT
from .schema import FramePolicy

CONFIGURATION_FILE = os.path.join("data", "fast.yaml")
FRAMES_SECTION = "frames"
MODEL_EDGES_KEY = "model_longest_edge"
DEFAULT_LONGEST_EDGE_IN_PIXELS = 1024
DEFAULT_JPEG_QUALITY = 70
DEFAULT_CHANGE_THRESHOLD = 2.0
DEFAULT_HEARTBEAT_IN_SECONDS = 2.5
LOWEST_JPEG_QUALITY = 1
HIGHEST_JPEG_QUALITY = 95


def policy_for(model_id: str | None = None, loader: Callable[[], dict] | None = None) -> FramePolicy:
    """The frame policy from data/fast.yaml `frames:`, with a model's own longest edge.

    Args:
        model_id: The model the picture is sent to, when one is known.
        loader: Overrides reading the configuration file, for tests.

    Returns:
        The policy, with the longest edge of the first matching model prefix.
    """
    section = _frames_section(loader)
    policy = _default_policy(section)
    edge = _model_longest_edge(section, model_id)
    return policy if edge is None else replace(policy, longest_edge_in_pixels=edge)


def _frames_section(loader: Callable[[], dict] | None) -> dict:
    configuration = loader() if loader is not None else _default_configuration()
    return configuration.get(FRAMES_SECTION) or {}


@lru_cache(maxsize=1)
def _default_configuration() -> dict:
    with open(os.path.join(ROOT, CONFIGURATION_FILE), encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _default_policy(section: dict) -> FramePolicy:
    return FramePolicy(
        longest_edge_in_pixels=_positive_int(section.get("longest_edge"), DEFAULT_LONGEST_EDGE_IN_PIXELS),
        jpeg_quality=_jpeg_quality(section.get("jpeg_quality")),
        change_threshold=_positive_number(section.get("change_threshold"), DEFAULT_CHANGE_THRESHOLD),
        heartbeat_in_seconds=_positive_number(section.get("heartbeat_s"), DEFAULT_HEARTBEAT_IN_SECONDS),
    )


def _model_longest_edge(section: dict, model_id: str | None) -> int | None:
    if not model_id:
        return None

    for prefix, edge in (section.get(MODEL_EDGES_KEY) or {}).items():
        if model_id.startswith(str(prefix)):
            return _positive_int(edge, DEFAULT_LONGEST_EDGE_IN_PIXELS)

    return None


def _positive_int(value: object, fallback: int) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    return fallback


def _positive_number(value: object, fallback: float) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0:
        return float(value)
    return fallback


def _jpeg_quality(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return min(HIGHEST_JPEG_QUALITY, max(LOWEST_JPEG_QUALITY, value))
    return DEFAULT_JPEG_QUALITY
