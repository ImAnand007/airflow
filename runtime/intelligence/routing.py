from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .. import look, researchnote
from ..fast import Router
from ..lang import all_packs, fold
from ..progress.goals import parse_goal
from . import outcomes
from .policy import ROUTING_MODELS, VISUAL_MODELS, Policy
from .request import Request

_HARD_CONTROLS = frozenset({"slider", "stepper", "popup", "combobox", "menubutton", "tab", "cell", "textarea"})
_PRIMARY_MODELS = ROUTING_MODELS[:2]


@dataclass(frozen=True)
class Route:
    category: str
    model: str
    reasoning: bool = False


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

    def choose(self, request: Request, recovery: str | None) -> Route:
        """Respect manual choices and keep picture authorization separate from model routing."""
        if not self._is_automatic() or self.primary not in _PRIMARY_MODELS:
            return self._clear_complex_route(request, Route("", self.primary))

        if request.picture:
            if not self.policy.visual_model and look.model():
                return self._clear_complex_route(request, Route("", self.primary))
            return self._clear_complex_route(request, self._select("visual", self.policy.visual_model or self.primary))

        if recovery and self.policy.allow_recovery:
            return self._clear_complex_route(request, self._select("recovery", self.policy.recovery_model or recovery))

        if self._should_keep_complex_route(request):
            route = self._select("complex", self.policy.complex_model or self.primary)
            self._remember_complex_route(request, route)
            return route

        return self._clear_complex_route(request, Route("", self.primary))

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

    def _select(self, category: str, default: str) -> Route:
        model = default
        if self.policy.adaptive:
            allowed = VISUAL_MODELS if category == "visual" else ROUTING_MODELS
            candidates = tuple(dict.fromkeys(name for name in (default, self.primary) if name in allowed))
            if len(candidates) > 1:
                model = outcomes.preferred(self.path, category, candidates)

        return Route(category, model, self.policy.reasoning)
