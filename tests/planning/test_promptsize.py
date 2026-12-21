"""The planner's instructions stay short and name no particular app, site or game."""
from __future__ import annotations

import os
import re

from runtime.lang import ROOT

PLANNER_PROMPT = os.path.join(ROOT, "data", "prompts", "planner.txt")
MAXIMUM_INSTRUCTIONS_BYTES = 8 * 1024
NAMED_PRODUCTS = (
    "safari", "chrome", "firefox", "finder", "gmail", "youtube", "spotify", "whatsapp", "slack",
    "discord", "figma", "photoshop", "excel", "powerpoint", "chess", "checkers", "tetris",
    "minecraft", "roblox", "instagram", "facebook", "tiktok", "netflix", "twitter", "linkedin",
)


def _instructions() -> str:
    with open(PLANNER_PROMPT, encoding="utf-8") as stream:
        return stream.read()


def test_the_planner_instructions_stay_under_the_size_limit() -> None:
    assert len(_instructions().encode("utf-8")) <= MAXIMUM_INSTRUCTIONS_BYTES


def test_the_planner_instructions_name_no_app_site_or_game() -> None:
    text = _instructions().lower()

    for product in NAMED_PRODUCTS:
        assert not re.search(rf"\b{product}\b", text), product
