from __future__ import annotations

import copy
import os
import sys
from functools import cache

import yaml

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# The data file that carries one platform's overlay, named for the platform rather than the system.
_FILES = {"win32": "windows.yaml"}
# A platform overlay adds to these keys, so a rule written once stays a rule on every platform;
# any other key the overlay names replaces the neutral value.
_ADDITIVE_KEYS = frozenset({
    "browser_bundles", "private_bundles", "terminal_bundles", "messaging_bundles",
    "risky_keys", "secure_subroles",
})


def platform_key(platform: str | None = None) -> str:
    """The data key for a platform name, defaulting to the running platform."""
    return sys.platform if platform is None else platform


def overlay(block_name: str, platform: str | None = None) -> dict:
    """The keys a platform adds to one data block (data/windows.yaml), or {} when it adds none."""
    key = platform_key(platform)
    file_name = _FILES.get(key)
    if file_name is None:
        return {}

    block = _platform_document(file_name).get(key, {}).get(block_name) or {}
    return copy.deepcopy(block)


def merged(base: dict, block_name: str, platform: str | None = None) -> dict:
    """`base` with the platform's overlay for one block applied."""
    extra = overlay(block_name, platform)
    if not extra:
        return base

    result = dict(base)
    for key, value in extra.items():
        result[key] = _extended(result[key], value) if key in _ADDITIVE_KEYS and key in result else value

    return result


@cache
def document(path: str, block_name: str, platform: str | None = None) -> dict:
    """Read a YAML data file and apply the platform's overlay for one block, once.

    Args:
        path: The data file to read.
        block_name: The overlay block that file carries for the platform.
        platform: Overrides the running platform, for tests.
    """
    with open(path, encoding="utf-8") as stream:
        base = yaml.safe_load(stream) or {}

    return merged(base, block_name, platform)


@cache
def _platform_document(file_name: str) -> dict:
    with open(os.path.join(_ROOT, "data", file_name), encoding="utf-8") as stream:
        return yaml.safe_load(stream) or {}


def _extended(base_value: object, extra: object) -> object:
    if isinstance(base_value, dict) and isinstance(extra, dict):
        merged_value = dict(base_value)
        for key, value in extra.items():
            merged_value[key] = _extended(merged_value[key], value) if key in merged_value else value
        return merged_value

    if isinstance(base_value, list) and isinstance(extra, list):
        return base_value + [entry for entry in extra if entry not in base_value]

    return extra
