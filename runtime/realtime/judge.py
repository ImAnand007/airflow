from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Protocol

from .. import context, draftprivacy
from ..binding import Accessibility
from ..judge.local import LocalJudge
from ..judge.schema import Answer, Evidence, Judge, Question
from ..snapshot import Projection, Snapshot


class ScreenReader(Protocol):
    ax: Accessibility

    def front(self) -> dict[str, object] | None:
        """Read the app currently in front."""


class ScreenJudge:
    name = "screen"

    def __init__(self, read_screen: Callable[[], Snapshot], reader: ScreenReader,
                 build_judge: Callable[[], Judge]) -> None:
        self._read_screen = read_screen
        self._reader = reader
        self._build_judge = build_judge
        self._snapshot: Snapshot | None = None
        self._local = LocalJudge()

    def read_screen(self) -> Snapshot:
        """Read the screen whose evidence the conversation may ask about."""
        self._snapshot = self._read_screen()

        return self._snapshot

    def decide(self, questions: Sequence[Question], evidence: Evidence,
               timeout_in_seconds: float) -> list[Answer]:
        """Ask the planner's judge only while the original screen remains public."""
        if not self._is_public(evidence):
            return self._local.decide(questions, evidence, timeout_in_seconds)

        judge = self._build_judge()
        if not self._is_public(evidence):
            judge = self._local

        return judge.decide(questions, evidence, timeout_in_seconds)

    def _is_public(self, evidence: Evidence) -> bool:
        try:
            return self._can_send(evidence)
        except Exception:  # An unreadable front cannot authorize sending screen evidence.
            return False

    def _can_send(self, evidence: Evidence) -> bool:
        snapshot = self._snapshot
        if snapshot is None or snapshot.binding is None or draftprivacy.is_private_snapshot(snapshot):
            return False
        if evidence.picture is not None or evidence.text != snapshot.render(Projection()):
            return False

        app = snapshot.app or {}
        pid, bundle = app.get("pid"), app.get("bundle_id")
        front = self._reader.front()
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 or not isinstance(bundle, str) or not bundle:
            return False
        if not isinstance(front, dict) or front.get("pid") != pid or front.get("bundle_id") != bundle:
            return False
        if not snapshot.binding.matches(self._reader.ax, pid):
            return False

        return not draftprivacy.is_private_place(context.front_url(self._reader), bundle)
