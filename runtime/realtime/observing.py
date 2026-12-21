from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..snapshot import Snapshot


@runtime_checkable
class Observation(Protocol):
    def bind(self, snapshot: Snapshot) -> None:
        """Start watching from this screen snapshot."""

    def clear(self) -> None:
        """Forget the bound snapshot and any watched regions."""

    def has_changed(self) -> bool:
        """Whether the watched screen changed, was lost or is no longer bound."""
