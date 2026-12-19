"""The local selector's prompt, in one place, so training and inference build the same text.

    text = render(tokenizer, snapshot, candidate_ids, lang, command, history)

The model reads a shortlist of the screen (action/prefilter.py), what was already done, the
language and the command, and replies with action lines.
"""
from __future__ import annotations

import os

from runtime import environment
from runtime.axtree import ROOT, Snapshot

# How many elements the prefilter passes on. Measured on unseen screens: 8 is both faster and more
# accurate than 16 (fewer distractors); the right element is in the top 8 for 96-98% of commands.
K = int(environment.variable("K") or "8")
_SYSTEM: str | None = None


def system() -> str:
    global _SYSTEM
    if _SYSTEM is None:
        with open(os.path.join(ROOT, "data", "prompts", "selector.txt"), encoding="utf-8") as f:
            _SYSTEM = f.read().strip()
    return _SYSTEM


# The words around the data are part of what the model learnt: its weights (models/selector) were
# trained on exactly this text, and with any other they answer worse or not at all (17 Dec 2026: a
# rewording with data fences made the selector fail to load, and nothing in the tests said so).
# What protects it from text on the screen that reads like an order is not the wording but the
# check on its answer (action/mlx_selector.py: validate): only ids it was shown, only our verbs.
# Change this text only together with a training run, and then data/prompts/selector.txt with it.
def elements_text(snap: Snapshot | None, ids: list[int]) -> str:
    if snap is None:
        return "(none)"
    head = f'app "{snap.app.get("name", "")}"' + (f' window "{snap.window[:60]}"' if snap.window else "")
    return "\n".join([head] + [snap.get(i).line() for i in ids if snap.get(i) is not None])


def user_text(snap: Snapshot | None, ids: list[int], lang: str, command: str, history: list[str]) -> str:
    done = "; ".join(history) if history else "-"
    return f"Elements:\n{elements_text(snap, ids)}\n\nDone: {done}\nLanguage: {lang}\nCommand: {command}"


def messages(snap, ids, lang, command, history) -> list[dict]:
    return [{"role": "system", "content": system()}, {"role": "user", "content": user_text(snap, ids, lang, command, history)}]


def render(tokenizer, snap, ids, lang, command, history) -> str:
    """The chat-formatted prompt, ready for the assistant's reply (no thinking block)."""
    return tokenizer.apply_chat_template(messages(snap, ids, lang, command, history), tokenize=False,
                                         add_generation_prompt=True, enable_thinking=False)
