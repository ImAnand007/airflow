from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .. import longtask, look, researchnote
from ..fast import Router
from ..lang import all_packs, fold
from ..progress.goals import parse_goal
from . import outcomes
from .catalog import FAST, THINKING
from .policy import ROUTING_MODELS, VISUAL_MODELS, Policy, tier_model
from .request import Request

_HARD_CONTROLS = frozenset({"slider", "stepper", "popup", "combobox", "menubutton", "tab", "cell", "textarea"})
_PRIMARY_MODELS = ROUTING_MODELS[:2]
_LENGTHENED_MARK = longtask.LENGTHENED.partition("{")[0]


@dataclass(frozen=True)
class Route:
    category: str
    model: str
    reasoning: bool = False
    tier: str = FAST


def is_lengthened(history: list[str]) -> bool:
    """Whether the planner of this run already called the request long (runtime/longtask.py)."""
    return any(line.startswith(_LENGTHENED_MARK) for line in history)


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", fold(text)))


@lru_cache(maxsize=1)
def _markers() -> tuple[str, ...]:
    return tuple(f" {_words(marker)} " for pack in all_packs() for marker in pack.fast.get("complex_controls", ()))


def is_complex(request: Request) -> bool:
    """Recognize research, task language and difficult controls without executing local rules."""
    language = request.language
    if researchnote.matches_request(request.transcript, language):
        return True

    if parse_goal(request.transcript, language) is not None:
        return True

    words = _words(request.transcript)
    padded = f" {words} "
    if any(marker in padded for marker in _markers()):
        return True

    if request.snapshot:
        for element in request.snapshot.elements:
            if element.kind not in _HARD_CONTROLS or element.secure:
                continue
            label = _words(element.label)
            if label and f" {label} " in padded:
                return True

    router = Router()
    return router.task_like(words, language) or len(router.clauses(request.transcript, language)) > 1


@dataclass(frozen=True)
class Routing:
    policy: Policy
    path: Path
    primary: str

    def choose(self, request: Request, recovery: str | None, tier: str = FAST) -> Route:
        """Respect manual choices and keep picture authorization separate from model routing."""
        if not self._is_automatic() or self.primary not in _PRIMARY_MODELS:
            return self._clear_complex_route(request, self._plain_route(tier))

        if request.picture:
            if not self.policy.visual_model and look.model():
                return self._clear_complex_route(
                    request, Route("", self._own_model(tier), reasoning=tier == THINKING, tier=tier))
            return self._clear_complex_route(
                request, self._select("visual", self.policy.visual_model or self._own_model(tier), tier))

        if recovery and self.policy.allow_recovery:
            return self._clear_complex_route(
                request, self._select("recovery", self.policy.recovery_model or recovery, tier))

        if self._should_keep_complex_route(request):
            route = self._select("complex", self.policy.complex_model or self._own_model(tier), tier)
            self._remember_complex_route(request, route)
            return route

        return self._clear_complex_route(request, self._plain_route(tier))

    def _plain_route(self, tier: str) -> Route:
        """Pick the account's model for this tier unless the user pinned one or chose a priority."""
        wanted = tier == THINKING or self.policy.profile == "balanced"
        if not self.policy.model and wanted:
            model = tier_model(self.policy.primary, tier)
            if model:
                return Route("", model, reasoning=tier == THINKING, tier=tier)

        return Route("", self.primary, reasoning=tier == THINKING, tier=tier)

    def _own_model(self, tier: str) -> str:
        """The model of this tier when the user left the choice automatic: a task keeps its own
        model on every route, with or without a picture."""
        if tier != THINKING:
            return self.primary

        return tier_model(self.policy.primary, tier) or self.primary

    def _is_automatic(self) -> bool:
        return self.policy.primary == "key" and not self.policy.model and self.policy.profile == "balanced"

    def _should_keep_complex_route(self, request: Request) -> bool:
        if not (self.policy.complex_model or self.policy.reasoning or self.policy.adaptive):
            return False
        if request.conversation is not None and request.conversation.uses_complex_route:
            return True
        return is_complex(request)

    def _remember_complex_route(self, request: Request, route: Route) -> None:
        if request.conversation is None:
            return
        request.conversation.select_model(route.model)
        request.conversation.keep_complex_route(True)

    @staticmethod
    def _clear_complex_route(request: Request, route: Route) -> Route:
        if request.conversation is not None:
            request.conversation.keep_complex_route(False)
        return route

    def _select(self, category: str, default: str, tier: str = FAST) -> Route:
        model = default
        if self.policy.adaptive and tier != THINKING:
            allowed = VISUAL_MODELS if category == "visual" else ROUTING_MODELS
            candidates = tuple(dict.fromkeys(name for name in (default, self.primary) if name in allowed))
            if len(candidates) > 1:
                model = outcomes.preferred(self.path, category, candidates)

        return Route(category, model, self.policy.reasoning or tier == THINKING, tier)
