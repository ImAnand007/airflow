from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from ..snapshot import Snapshot
from .resolver import Found

if TYPE_CHECKING:
    from .agent import LiveAgent


class ScreenState:
    def __init__(self, agent: LiveAgent) -> None:
        self._agent = agent

    def after_action(self) -> None:
        """Note that an action or cancellation changed the screen and its references."""
        agent = self._agent
        with agent._execution.state_lock:
            agent._snapshot = None
            self.expire_references()
        agent._execution.clear_observation()

    def expire_references(self) -> None:
        """Advance the screen revision so every earlier reference expires."""
        agent = self._agent
        with agent._execution.state_lock:
            agent._revision += 1
            agent._references.clear()

    def consume_screen_change(self) -> bool:
        """Expire references when the delegated task reported a screen change."""
        if not self._agent._deps.task.consume_screen_change():
            return False
        self.after_action()
        return True

    def read_and_advance(self) -> Snapshot:
        """Read the screen and make it current only while the screen and job are still current."""
        agent = self._agent
        with agent._execution.state_lock:
            revision_before = agent._revision
        snapshot = agent._deps.read_screen()
        with agent._execution.state_lock:
            if agent._execution.is_job_cancelled() or agent._revision != revision_before:
                return snapshot
            agent._revision += 1
            agent._snapshot = snapshot
        agent._execution.bind_observation(snapshot)
        return snapshot

    def screen(self) -> Snapshot:
        """The cached snapshot, or a fresh read when there is none or a task is running."""
        agent = self._agent
        self.consume_screen_change()
        if agent._deps.task.is_running():
            with agent._execution.state_lock:
                agent._snapshot = None
        with agent._execution.state_lock:
            snapshot = agent._snapshot
        if snapshot is None:
            return self.read_and_advance()
        return snapshot

    def fresh_screen(self) -> Snapshot:
        """Read the screen anew for find or check, expiring stale targets on external change."""
        agent = self._agent
        self.consume_screen_change()
        with agent._execution.state_lock:
            stored = agent._snapshot
        if agent._execution.observation_changed() and stored is not None:
            self.after_action()
        if agent._deps.task.is_running():
            with agent._execution.state_lock:
                agent._snapshot = None
        with agent._execution.state_lock:
            snapshot = agent._snapshot
            revision_before = agent._revision
        if snapshot is None:
            return self.read_and_advance()

        snapshot = agent._deps.read_screen()
        with agent._execution.state_lock:
            if agent._execution.is_job_cancelled() or agent._revision != revision_before:
                return snapshot
            if agent._snapshot is not None and _snapshot_differs(agent._snapshot, snapshot):
                self.expire_references()
            agent._snapshot = snapshot
        agent._execution.bind_observation(snapshot)
        return snapshot

    def locate(self, description: str, snapshot: Snapshot) -> Found | None:
        """Find a target on a snapshot, refusing it when the snapshot is no longer current."""
        located = self._locate_on(description, snapshot)
        return None if located is None else located[0]

    def find_fresh(self, description: str) -> str | None:
        """Resolve a target on a fresh screen and remember it only while the screen is current."""
        agent = self._agent
        snapshot = self.fresh_screen()
        located = self._locate_on(description, snapshot)
        if located is None:
            return None
        found, revision = located
        with agent._execution.state_lock:
            if agent._snapshot is not snapshot or agent._revision != revision:
                return None
            agent._reference_count += 1
            token = f"t{agent._reference_count}"
            agent._references[token] = (found, revision)
            return token

    def _locate_on(self, description: str, snapshot: Snapshot) -> tuple[Found, int] | None:
        agent = self._agent
        with agent._execution.state_lock:
            if agent._snapshot is not snapshot:
                return None
            revision = agent._revision
        found = agent._resolver.find(description, snapshot)
        if self.consume_screen_change():
            return None
        if found is None:
            return None
        with agent._execution.state_lock:
            if agent._snapshot is not snapshot or agent._revision != revision:
                return None
            return found, revision

    def resolve_description(self, description: str) -> Found | None:
        """Resolve a described target on the cached or newly read screen."""
        return self.locate(description, self.screen())

    def reference(self, token: str) -> Found | None:
        """A remembered reference, only while the screen revision is unchanged."""
        agent = self._agent
        self.consume_screen_change()
        with agent._execution.state_lock:
            stored = agent._references.get(token)
            is_current = stored is not None and stored[1] == agent._revision
        if not is_current:
            return None
        if self.consume_screen_change():
            return None
        return stored[0]


def _snapshot_differs(before: Snapshot, after: Snapshot) -> bool:
    return replace(before, taken=0.0, stats={}) != replace(after, taken=0.0, stats={})
