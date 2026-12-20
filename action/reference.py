from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any

from runtime.lang import ROOT

MAX_SUBJECT_TOKENS = 24


@cache
def _prompt(introduction: bool) -> str:
    name = "topic.txt" if introduction else "reference.txt"
    return Path(ROOT, "data", "prompts", name).read_text(encoding="utf-8").strip()


def extract(model: Any, tokenizer: Any, text: str, *, introduction: bool = False) -> str:
    """Ask for a subject without the action prompt, screen, or previous turns."""
    from mlx_lm import generate

    messages = [{"role": "system", "content": _prompt(introduction)}, {"role": "user", "content": text}]
    prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)

    return generate(model, tokenizer, prompt=prompt, max_tokens=MAX_SUBJECT_TOKENS, verbose=False)
