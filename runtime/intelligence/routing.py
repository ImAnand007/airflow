from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from .. import awaited, longtask, look, watchadvice
from ..aiming import telling as aiming
from ..fast import Router
from ..lang import all_packs, fold
from ..model_options import LIVE_ROUTE, LIVE_SETUP_ROUTE
from ..moving import telling
from ..progress.goals import parse_goal
from ..result import STALE
from ..routing import activity_like
from . import outcomes
from .catalog import FAST, THINKING
from .native import native_model
from .policy import (ROUTING_MODELS, VISUAL_MODELS, Policy, recommended, strength, supports_picture,
                     tier_model)
from .request import Request

_HARD_CONTROLS = frozenset({"slider", "stepper", "popup", "combobox", "menubutton", "tab", "cell", "textarea"})
_LENGTHENED_MARK = longtask.LENGTHENED.partition("{")[0]
# The picture model of data/fast.yaml (look.model) is a model of this provider's own menu.
_PICTURE_PROVIDER = "openrouter"
LATEST_LINES = 3


@dataclass(frozen=True)
class Route:
    category: str
    model: str
    reasoning: bool = False
    tier: str = FAST


def is_lengthened(history: list[str]) -> bool:
    """Whether the planner of this run already called the request long (runtime/longtask.py)."""
    return any(line == longtask.CONTINUING or line.startswith(_LENGTHENED_MARK) for line in history)


def is_moment_near(request: Request) -> bool:
    """Whether what the task waits for may be happening: it is on watch, or its last line came too late for the screen."""
    came_late = f"-> {STALE}"

    return watchadvice.is_on(request.notes) or any(came_late in line for line in request.history[-LATEST_LINES:])


def _words(text: str) -> str:
    return " ".join(re.findall(r"\w+", fold(text)))


@lru_cache(maxsize=1)
def _markers() -> tuple[str, ...]:
    return tuple(f" {_words(marker)} " for pack in all_packs() for marker in pack.fast.get("complex_controls", ()))


def is_complex(request: Request) -> bool:
    """Recognize task language and difficult controls without executing local rules."""
    language = request.language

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
    account: str | None = None
    provider: str = ""

    def choose(self, request: Request, recovery: str | None, tier: str = FAST) -> Route:
        """Respect manual choices and keep picture authorization separate from model routing."""
        if self.policy.model:
            return self._clear_complex_route(request, self._pinned_route(tier))
        if self.policy.profile == "precise" and watchadvice.is_quiet(request.notes):
            return replace(self, policy=replace(self.policy, profile="balanced")).choose(request, recovery, tier)

        is_activity = self._is_activity(request)

        if live := self._live_model(request):          # as strong as a rescue at least, and quicker
            category = LIVE_ROUTE if is_moment_near(request) else LIVE_SETUP_ROUTE
            return self._clear_complex_route(request, Route(category, live, reasoning=self.policy.reasoning, tier=tier))

        if recovery and self.policy.allow_recovery:
            recovery_route = self._recovery_route(request, recovery, tier, is_activity)
            if recovery_route is not None:
                return self._clear_complex_route(request, recovery_route)

        if request.picture:
            return self._clear_complex_route(request, self._picture_route(tier, is_activity))

        if self._should_keep_complex_route(request, tier, is_activity):
            route = self._select("complex", self.policy.complex_model or self.own_model(tier, is_activity),
                                 tier, reasoning=is_activity)
            self._remember_complex_route(request, route)
            return route

        return self._clear_complex_route(request, self._plain_route(tier, is_activity))

    def _pinned_route(self, tier: str) -> Route:
        """A model the user pinned wins every route, profile and picture alike."""
        return Route("", self.primary, reasoning=self.policy.reasoning, tier=tier)

    def _plain_route(self, tier: str, is_activity: bool) -> Route:
        """Pick the model this account's profile and tier call for."""
        return Route("", self.own_model(tier, is_activity), reasoning=self.policy.reasoning or is_activity,
                     tier=tier)

    def _picture_route(self, tier: str, is_activity: bool) -> Route:
        """Prefer the picture model the user chose, then the look model, then this tier's own."""
        if self.policy.visual_model:
            return self._select("visual", self.policy.visual_model, tier, reasoning=is_activity)

        picture = self._picture_model()
        if picture:
            return Route("", picture, reasoning=self.policy.reasoning or is_activity, tier=tier)

        return self._select("visual", self.own_model(tier, is_activity), tier, reasoning=is_activity)

    def _picture_model(self) -> str:
        """The picture model configured for this planner, empty when its provider keeps none."""
        if self.provider != _PICTURE_PROVIDER:
            return ""

        return look.model()

    def _recovery_route(self, request: Request, recovery: str, tier: str, is_activity: bool) -> Route | None:
        """The stuck-task upgrade: a model that sees the turn and is no weaker than this one, or
        this one asked to think when its turns were not thinking."""
        account = self._account()
        own = self.own_model(tier, is_activity)
        model = self.policy.recovery_model or recovery
        if request.picture and not supports_picture(account, model):
            return None

        strength_gain = strength(account, model) - strength(account, own)
        if strength_gain <= 0 and (self.policy.reasoning or is_activity):
            return None
        if strength_gain < 0:
            model = own

        return self._select("recovery", model, tier, reasoning=True)

    def _is_activity(self, request: Request) -> bool:
        """Whether the request names an open-ended activity the rules route as a long task
        (runtime/routing.py: activity_like). What moves by itself does not wait for a slower and better answer,
        and a turn that only keeps watch needs none."""
        if telling.is_told(request.notes) or watchadvice.is_quiet(request.notes):
            return False

        return activity_like(request.transcript, request.language)

    @staticmethod
    def _is_steered(request: Request) -> bool:
        """Whether an open-ended activity runs in a window that moves by itself: a late answer there is a wrong one.

        So it is where this Mac worked out the places to choose from: the quickest model chose as well as the strongest.
        """
        if telling.is_placed(request.notes) or aiming.has_ways(request.notes):
            return True

        said, language = request.transcript, request.language

        return (telling.is_told(request.notes) and not watchadvice.is_on(request.notes)
                and activity_like(said, language) and not awaited.depends_on_a_condition(said, language))

    def _live_model(self, request: Request) -> str:
        """A stronger model for a request that has to act in time on what has not happened yet: there is no second try.

        It is the account's balanced recommendation, and the precise one only for the person who chose that priority.
        Empty for every other request, for a turn that brings no news and for a choice of the user.
        """
        policy = self.policy
        if policy.profile == "fast" or policy.visual_model or policy.complex_model:
            return ""
        if watchadvice.is_quiet(request.notes) or self._is_steered(request):
            return ""
        if not awaited.is_live(request.transcript, request.language):
            return ""
        account = self._account()
        priority = "precise" if policy.profile == "precise" else "balanced"

        return native_model(account, recommended(account, priority) or "")

    def own_model(self, tier: str, is_activity: bool = False) -> str:
        """The model of this tier when the user left the choice automatic: a task keeps its own
        model on every route, with or without a picture. An open-ended activity takes the account's
        balanced recommendation, the model the stuck-task rescue uses, from its first round; the
        precise priority is a stronger model of its own and keeps it."""
        account = self._account()
        if self.policy.profile == "precise":
            model = recommended(account, "precise") or self.primary
        elif is_activity:
            model = recommended(account, "balanced") or self.primary
        else:
            model = tier_model(account, tier) or self.primary
        return native_model(account, model)

    def _account(self) -> str:
        """The account that is actually connected, over the one saved in the policy."""
        return self.account or self.policy.primary

    def _should_keep_complex_route(self, request: Request, tier: str, is_activity: bool) -> bool:
        if not (self.policy.complex_model or self.policy.reasoning or self.policy.adaptive):
            return False
        if self.policy.complex_model and tier == THINKING:
            return True
        if request.conversation is not None and request.conversation.uses_complex_route:
            return True
        if is_activity:
            return False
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

    def _select(self, category: str, default: str, tier: str = FAST, reasoning: bool = False) -> Route:
        model = default
        if self.policy.adaptive and tier != THINKING:
            allowed = VISUAL_MODELS if category == "visual" else ROUTING_MODELS
            candidates = tuple(dict.fromkeys(name for name in (default, self.primary) if name in allowed))
            if len(candidates) > 1:
                model = outcomes.preferred(self.path, category, candidates)

        return Route(category, model, self.policy.reasoning or reasoning, tier)
