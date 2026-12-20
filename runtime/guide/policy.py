from __future__ import annotations

import os
from functools import cache

import yaml

from ..actiontiming import NON_EFFECT_VERBS
from ..actions import VERBS, Action
from ..lang import ROOT
from .schema import GuideDecision

DATA_FILE = os.path.join(ROOT, "data", "guide.yaml")


@cache
def _document() -> dict:
    with open(DATA_FILE, encoding="utf-8") as stream:
        document = yaml.safe_load(stream)
    if not isinstance(document, dict):
        raise ValueError("guide configuration must be a mapping")
    return document


@cache
def showing_verbs() -> frozenset[str]:
    """The verbs guide mode may run: the ones that only show something."""
    listed = _document().get("showing_verbs")
    if not isinstance(listed, list) or not listed:
        raise ValueError("guide configuration needs a showing_verbs list")

    names = frozenset(str(verb) for verb in listed)
    unknown = names - set(VERBS)
    if unknown:
        raise ValueError(f"guide configuration names unknown verbs: {sorted(unknown)}")

    acting = names - NON_EFFECT_VERBS
    if acting:
        raise ValueError(f"guide configuration names verbs that change the Mac: {sorted(acting)}")
    return names


def _refusal() -> str:
    template = _document().get("refused")
    if not isinstance(template, str) or not template:
        raise ValueError("guide configuration needs a refused line")
    return template


def allows(action: Action) -> GuideDecision:
    """Whether guide mode may run this action, and why the planner is told when it may not."""
    if action.verb in showing_verbs():
        return GuideDecision(True)
    return GuideDecision(False, _refusal().format(verb=action.verb))
