from __future__ import annotations

import functools
import inspect
import os
from collections.abc import Callable
from functools import lru_cache

from ..actions import Action
from ..executor import FAILED, Result
from ..lang import ROOT
from . import policy

GUIDE_MODE = "guide"


@lru_cache(maxsize=1)
def prompt() -> str:
    """The guide instructions the planner is given as its system message."""
    from .. import prompt as prompt_file

    path = os.path.join(ROOT, "data", "prompts", "guide.txt")
    info = os.stat(path)
    return prompt_file._read_prompt_file(path, (info.st_ino, info.st_mtime_ns, info.st_size))


class Gate:
    def __init__(self, executor) -> None:
        object.__setattr__(self, "_executor", executor)
        object.__setattr__(self, "active", False)

    def run(self, action: Action, snap, lang_code: str, wait: bool = True, **kwargs) -> Result:
        """Run the action, or tell the planner why guide mode refuses it so it shows instead."""
        decision = policy.allows(action)
        if self.active and not decision.allowed:
            return Result(FAILED, action.line(), decision.reason)
        return self._executor.run(action, snap, lang_code, wait, **kwargs)

    def __getattr__(self, name: str):
        return getattr(object.__getattribute__(self, "_executor"), name)

    def __setattr__(self, name: str, value) -> None:
        if name in ("_executor", "active"):
            object.__setattr__(self, name, value)
            return
        setattr(self._executor, name, value)


def wrap(executor):
    """The executor behind the guide gate, or the gate it already is."""
    return executor if isinstance(executor, Gate) else Gate(executor)


class Guide:
    def __init__(self, executor) -> None:
        from .. import preferences

        self.executor = wrap(executor)
        self.active = preferences.mode() == GUIDE_MODE
        self.executor.active = self.active

    def is_active(self) -> bool:
        """Whether the guide prompt is being put on the planners right now."""
        return self.active

    def set(self, text: str, lang: str, cloud: object | None = None) -> None:
        """Guide mode is on when the person saved it, or the words ask to be shown how to do something."""
        from .. import preferences
        from . import request as guide_request

        asked = bool(text.strip()) and guide_request.is_guide_request(text, lang)
        self.active = preferences.mode() == GUIDE_MODE or asked
        self.executor.active = self.active
        if cloud is not None:
            self.watch(cloud, "brain")

    def watch(self, holder: object, attribute: str) -> None:
        """Wrap the planner at `holder.attribute` so the guide prompt is its system message."""
        brain = getattr(holder, attribute, None)
        wrapped = wrap_brain(brain, self.is_active)
        if wrapped is not brain:
            setattr(holder, attribute, wrapped)


class GuideBrain:
    def __init__(self, brain, is_active: Callable[[], bool]) -> None:
        object.__setattr__(self, "_brain", brain)
        object.__setattr__(self, "_is_active", is_active)
        object.__setattr__(self, "plan", self._wrap(brain.plan))

    def _wrap(self, underlying):
        # wraps keeps the planner's own plan signature, so the session passes it the same arguments.
        @functools.wraps(underlying)
        def plan(*args, **kwargs):
            if self._is_active():
                kwargs["system"] = prompt()
            return underlying(*args, **kwargs)
        return plan

    def __getattr__(self, name: str):
        return getattr(object.__getattribute__(self, "_brain"), name)

    def __setattr__(self, name: str, value) -> None:
        if name in ("_brain", "_is_active", "plan"):
            object.__setattr__(self, name, value)
            return
        setattr(self._brain, name, value)


def wrap_brain(brain, is_active: Callable[[], bool]):
    """The planner with the guide prompt as its system instructions, when it takes a system message."""
    if brain is None or isinstance(brain, GuideBrain) or not _takes_system(brain):
        return brain
    return GuideBrain(brain, is_active)


def _takes_system(brain) -> bool:
    if not hasattr(brain, "plan"):
        return False
    try:
        parameters = inspect.signature(brain.plan).parameters
    except (TypeError, ValueError):
        return False
    return "system" in parameters
