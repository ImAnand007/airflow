from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AppBehavior:
    name: str
    bundle_id: str
    labels: tuple[str, ...]
    reacts_with: str = "Result"
    report_delay_ms: float = 0.0
    disables_pressed: bool = False


@dataclass(frozen=True)
class Scenario:
    name: str
    request: str
    lang: str
    replies: tuple[tuple[str, ...], ...]
    app: AppBehavior
    expected_actions: int = 1


@dataclass
class Timings:
    first_action_ms: float | None = None
    done_ms: float = 0.0
    planner_calls: int = 0
    pictures: int = 0
    rounds: int = 0
    success: bool = False
    actions: int = 0
    model_ms: float = 0.0
    app_ms: float = 0.0
    model_ms_before_first_action: float = 0.0

    @property
    def first_action_overhead_ms(self) -> float:
        """The loop's own cost up to the first action, with the model time before it removed."""
        if self.first_action_ms is None:
            return 0.0

        return round(self.first_action_ms - self.model_ms_before_first_action, 1)

    @property
    def done_overhead_ms(self) -> float:
        """The loop's own cost to done, with the simulated model and app time removed."""
        return round(self.done_ms - self.model_ms - self.app_ms, 1)
