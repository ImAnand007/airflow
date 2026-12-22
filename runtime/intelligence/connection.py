from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING

from .. import cloud, lang, providers, support
from ..measurement import Measurement
from ..metrics import Store
from ..plancache import PlanCache, configured_path
from ..planner import BrainError, ChatBrain
from ..providers import spec
from ..providers.base import Brain, Provider
from ..providers.program import ProgramProvider
from ..session import Session
from .budget import Allowance
from .dispatch import Controls, Dispatch, VisualDispatch
from .policy import effective_policy, known_models, read_policy
from .ranking import preferred
from .request import takes_picture

if TYPE_CHECKING:
    from ..live import LiveCommand

UNAVAILABLE_WARNING_KEY = "no_planner"


def _build(account: str, selected: str | None = None, latency_routing: bool = False,
           choose: Callable[[str], Provider | None] | None = None,
           folder: Path | None = None) -> Brain:
    model = _selected_model(account, selected, folder)
    provider = (choose or providers.choose)(account)
    if provider is None:
        raise BrainError("Account unavailable")

    is_program = isinstance(provider, ProgramProvider)
    if model is not None and is_program:
        provider = provider.with_model(model)
    brain = provider.brain()
    if model is not None and not is_program:
        _apply_model(brain, model)
    if isinstance(brain, ChatBrain):
        brain.configure_latency_routing(latency_routing)

    return brain


def _apply_model(brain: Brain, model: str) -> None:
    """Give the selected model to any brain that accepts one; refuse the rest."""
    if not hasattr(brain, "model"):
        raise BrainError("The selected provider does not support model selection")

    brain.model = model


def _selected_model(account: str, selected: str | None, folder: Path | None = None) -> str | None:
    if selected is None:
        return None
    if not isinstance(selected, str) or selected not in known_models(account, folder):
        raise BrainError("The selected model is unavailable for this account")

    return selected


def _explicit_model(account: str) -> str | None:
    try:
        parsed = spec.parse(account)
    except ValueError:
        return None

    return parsed.model


def _build_live_planner(primary: ChatBrain, controls: Controls) -> Brain:
    from .live import LivePlanner
    return LivePlanner(primary, controls)


def _english() -> str:
    return "en"


class Connection:
    def __init__(self, live: LiveCommand, folder: Path, warn: Callable[[str], None],
                 choose: Callable[[str], Provider | None] | None = None,
                 build_live_planner: Callable[[ChatBrain, Controls], Brain] | None = None,
                 language: Callable[[], str] = _english):
        self.live = live
        self.folder = folder
        self.warn = warn
        self.language = language
        self.choose = choose
        self.build_live_planner = build_live_planner or _build_live_planner
        self.policy_path = folder / "intelligence.json"
        self.allowance = Allowance(folder / "usage.sqlite3")
        self._generation = 0
        self._loaded = -1
        self._warned = -1
        self.lock = RLock()
        self.plans_path = configured_path()
        self.live.plans_path = self.plans_path

    def invalidate(self) -> None:
        """Retire the old credentials immediately, including in-flight draft results."""
        self._generation += 1

    def refresh(self) -> None:
        """Attach the selected account before the next command takes its first snapshot."""
        with self.lock:
            self._refresh()

    def _refresh(self) -> None:
        generation = self._generation
        if self._loaded == generation:
            return
        self.live.cloud = None
        self.live.plans = None
        try:
            if cloud.allowed() and cloud.planner_name() != "none":
                self._connect(generation)
            self._loaded = generation
        except (ValueError, OSError, BrainError):
            self._warn_once(generation)

    def _warn_once(self, generation: int) -> None:
        """Say that the planner is unavailable once for each choice of account, not at every command."""
        if self._warned != generation:
            self._warned = generation
            self.warn(lang.warning_words(self.language(), UNAVAILABLE_WARNING_KEY))

    def _connect(self, generation: int) -> None:
        account = cloud.planner_name()
        policy = effective_policy(read_policy(self.policy_path), account)
        explicit = _explicit_model(account)
        if explicit is not None:
            policy = replace(policy, model=explicit)
        primary = _build(account, preferred(self.allowance.path, account, policy), policy.latency_routing,
                         self.choose, folder=self.folder)
        fallback = policy.backup(account)
        controls = Controls(
            policy, self.allowance, self.live.measurement,
            lambda: self._generation == generation and not self.live.ex.stop.is_set(),
            (lambda: _build(fallback, latency_routing=policy.latency_routing, choose=self.choose,
                            folder=self.folder))
            if fallback else None,
            self.live.revision,
        )
        if policy.gemini_live:
            brain = self._gemini_live_brain(primary, controls)
        else:
            dispatch = VisualDispatch if takes_picture(primary) else Dispatch
            brain = dispatch(primary, controls)
        session = Session(brain, self.live.ex, self.live.session.reader, log=lambda *_: None)
        session.revision = self.live.revision
        session.on_picture, session.on_checking = self.live._tell_looked, self.live._tell_checking
        self.live.cloud = session
        self.live.plans = PlanCache(self.plans_path)

    def _gemini_live_brain(self, primary: Brain, controls: Controls) -> Brain:
        """Reject mismatched primaries before constructing the opt-in live planner."""
        if not isinstance(primary, ChatBrain) or primary.provider != "gemini":
            raise BrainError("Gemini Live requires a compatible Gemini chat brain")
        return self.build_live_planner(primary, controls)


def configure(live: LiveCommand, automatic: bool, warn: Callable[[str], None],
              language: Callable[[], str] = _english) -> Connection | None:
    """Bind local statistics and the plans location even when every cloud provider is disabled."""
    folder = Path(support.APPLICATION_SUPPORT).expanduser() / support.FOLDER_NAME
    live.measurement = Measurement(Store(folder / "usage.sqlite3"))
    connection = Connection(live, folder, warn, language=language)
    if not automatic:
        return None
    live.refresh_planner = connection.refresh
    connection.refresh()
    if live.cloud is not None:
        live.cloud.picture_request = live.picture_request
        live._hand_vault()
    return connection
