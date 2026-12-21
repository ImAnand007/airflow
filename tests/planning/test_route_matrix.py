from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from runtime.intelligence.catalog import FAST, THINKING
from runtime.intelligence.policy import Policy
from runtime.intelligence.request import Request
from runtime.intelligence.routing import Routing

PLAIN = "press the button"
COMPLEX = "drag the selected row"
PICTURE = "data:image/jpeg;base64,AAAA"

KEY_FAST = "deepseek/deepseek-v4.1-flash-1214:nitro"
KEY_THINKING = "anthropic/claude-sonnet-5.5"
KEY_PRECISE = "openai/gpt-6.3-astra"
KEY_VISUAL = "anthropic/claude-sonnet-5"
KEY_COMPLEX = "openai/gpt-6.1-terra"
VERCEL_FAST = "deepseek/deepseek-v4.1-flash-1214-fast"
VERCEL_THINKING = "anthropic/claude-sonnet-5.5"
GEMINI_FAST = "gemini-3.5-flash-lite"
GEMINI_THINKING = "gemini-helium"
CLAUDE_FAST = "claude-haiku-5-5"
CLAUDE_THINKING = "claude-sonnet-5-5"
CLAUDE_PRECISE = "claude-opus-5-5"
CHATGPT_FAST = "gpt-6.1-terra"
CHATGPT_THINKING = "gpt-6.2-sol"
ACCOUNT_MODEL = {"key": KEY_FAST, "vercel": VERCEL_FAST, "gemini": GEMINI_FAST,
                 "claude": CLAUDE_THINKING, "chatgpt": CHATGPT_FAST}


@dataclass(frozen=True)
class Row:
    account: str
    tier: str
    expected: str
    profile: str = "balanced"
    transcript: str = PLAIN
    picture: str | None = None
    pinned: str = ""
    visual: str = ""
    complex: str = ""


ROWS = [
    Row("key", FAST, KEY_FAST),
    Row("key", THINKING, KEY_THINKING),
    Row("key", FAST, KEY_PRECISE, profile="precise"),
    Row("key", THINKING, KEY_PRECISE, profile="precise"),
    Row("key", FAST, KEY_FAST, profile="fast"),
    Row("key", THINKING, KEY_THINKING, profile="fast"),
    Row("vercel", FAST, VERCEL_FAST),
    Row("vercel", THINKING, VERCEL_THINKING),
    Row("gemini", FAST, GEMINI_FAST),
    Row("gemini", THINKING, GEMINI_THINKING),
    Row("claude", FAST, CLAUDE_FAST),
    Row("claude", THINKING, CLAUDE_THINKING),
    Row("claude", FAST, CLAUDE_PRECISE, profile="precise"),
    Row("chatgpt", FAST, CHATGPT_FAST),
    Row("chatgpt", THINKING, CHATGPT_THINKING),
    Row("key", FAST, KEY_FAST, picture=PICTURE),
    Row("key", THINKING, KEY_THINKING, picture=PICTURE),
    Row("key", FAST, KEY_VISUAL, picture=PICTURE, visual=KEY_VISUAL),
    Row("key", THINKING, KEY_VISUAL, picture=PICTURE, visual=KEY_VISUAL),
    Row("key", FAST, KEY_COMPLEX, transcript=COMPLEX, complex=KEY_COMPLEX),
    Row("key", THINKING, KEY_COMPLEX, transcript=COMPLEX, complex=KEY_COMPLEX),
    Row("key", FAST, KEY_COMPLEX, transcript=COMPLEX, complex=KEY_COMPLEX, profile="fast"),
    Row("key", THINKING, KEY_COMPLEX, complex=KEY_COMPLEX),
    Row("key", FAST, KEY_PRECISE, pinned=KEY_PRECISE),
    Row("key", THINKING, KEY_PRECISE, pinned=KEY_PRECISE),
    Row("key", FAST, KEY_PRECISE, pinned=KEY_PRECISE, picture=PICTURE, visual=KEY_VISUAL),
    Row("key", THINKING, KEY_PRECISE, pinned=KEY_PRECISE, complex=KEY_COMPLEX, transcript=COMPLEX),
]


def _label(row: Row) -> str:
    return "-".join((row.account, row.tier, row.profile, row.expected))


@pytest.mark.parametrize("row", ROWS, ids=_label)
def test_the_route_matrix_picks_the_model_the_kind_and_choices_call_for(row: Row, tmp_path: Path) -> None:
    policy = Policy(primary=row.account, profile=row.profile, model=row.pinned,
                    visual_model=row.visual, complex_model=row.complex)
    primary = row.pinned or ACCOUNT_MODEL[row.account]
    routing = Routing(policy, tmp_path / "usage", primary, row.account)
    request = Request("en", row.transcript, None, [], None, picture=row.picture, tier=row.tier)

    route = routing.choose(request, None, row.tier)

    assert route.model == row.expected


def test_a_connected_account_is_used_when_the_saved_primary_is_unset(tmp_path: Path) -> None:
    routing = Routing(Policy(primary="none"), tmp_path / "usage", GEMINI_FAST, "gemini")
    request = Request("en", PLAIN, None, [], None, tier=THINKING)

    assert routing.choose(request, None, THINKING).model == GEMINI_THINKING


def test_the_saved_primary_is_the_fallback_account_when_none_is_named(tmp_path: Path) -> None:
    routing = Routing(Policy(primary="gemini"), tmp_path / "usage", GEMINI_FAST)
    request = Request("en", PLAIN, None, [], None, tier=THINKING)

    assert routing.choose(request, None, THINKING).model == GEMINI_THINKING
