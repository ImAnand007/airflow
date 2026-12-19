from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from threading import RLock
from typing import TYPE_CHECKING

from .. import cloud, providers, support
from ..measurement import Measurement
from ..metrics import Store
from ..plancache import PlanCache, configured_path
from ..planner import BrainError, ChatBrain
from ..providers.base import Brain, Provider
from ..session import Session
from .budget import Allowance
from .dispatch import Controls, Dispatch, VisualDispatch
from .policy import read_policy
from .ranking import preferred

if TYPE_CHECKING:
    from ..live import LiveCommand


def _build(account: str, selected: str | None = None, latency_routing: bool = False,
           choose: Callable[[str], Provider | None] | None = None) -> Brain:
    provider = (choose or providers.choose)(account)
    if provider is None:
        raise BrainError("Account unavailable")

    brain = provider.brain()
    if isinstance(brain, ChatBrain):
        if selected:
            brain.model = selected
        brain.configure_latency_routing(latency_routing)
    return brain


class Connection:
    def __init__(self, live: LiveCommand, folder: Path, warn: Callable[[str], None],
                 choose: Callable[[str], Provider | None] | None = None):
        self.live = live
        self.warn = warn
        self.choose = choose
        self.policy_path = folder / "intelligence.json"
        self.allowance = Allowance(folder / "usage.sqlite3")
        self._generation = 0
        self._loaded = -1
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
            self.warn("Cloud planner unavailable. Check Intelligence settings.")

    def _connect(self, generation: int) -> None:
        policy = read_policy(self.policy_path)
        account = cloud.planner_name()
        primary = _build(account, preferred(self.allowance.path, account, policy), policy.latency_routing,
                         self.choose)
        fallback = policy.backup(account)
        controls = Controls(
            policy, self.allowance, self.live.measurement,
            lambda: self._generation == generation and not self.live.ex.stop.is_set(),
            (lambda: _build(fallback, latency_routing=policy.latency_routing, choose=self.choose))
            if fallback else None,
            self.live.revision,
        )
        dispatch = VisualDispatch if isinstance(primary, ChatBrain) else Dispatch
        session = Session(dispatch(primary, controls), self.live.ex, self.live.session.reader, log=lambda *_: None)
        session.revision = self.live.revision
        session.on_picture = self.live._tell_looked
        self.live.cloud = session
        self.live.plans = PlanCache(self.plans_path)


def configure(live: LiveCommand, automatic: bool, warn: Callable[[str], None]) -> Connection | None:
    """Bind local statistics and the plans location even when every cloud provider is disabled."""
    folder = Path(support.APPLICATION_SUPPORT).expanduser() / support.FOLDER_NAME
    live.measurement = Measurement(Store(folder / "usage.sqlite3"))
    connection = Connection(live, folder, warn)
    if not automatic:
        return None
    live.refresh_planner = connection.refresh
    connection.refresh()
    if live.cloud is not None:
        live.cloud.picture_request = live.picture_request
        live._hand_vault()
    return connection
