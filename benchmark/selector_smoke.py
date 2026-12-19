from __future__ import annotations

import argparse
import json
import os
from collections.abc import Callable, Iterator, MutableMapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

from benchmark.paired import percentile
from runtime.actions import Action
from runtime.lang import fold
from runtime.snapshot import Element, Snapshot

BUTTON_LABELS = (
    "Print", "Move", "Back", "Copy", "Close", "Cancel",
    "Help", "Preview", "Find", "Export", "Options", "Refresh",
)
FILLER_COUNTS = (36, 148)
MIXED_LABEL_EVERY = 20
MIXED_LABEL_TEMPLATE = "Project {index} - building an example from the Documents folder - file details 2026"
LANGUAGES = ("en", "es")
WARM_UP_RUNS = 1
DEFAULT_REPEATS = 1
P50_PERCENT = 50.0
P95_PERCENT = 95.0
MODEL_PARTS = ("selector", "prefilter")
MODEL_FILES = ("config.json", "model.safetensors")
OFFLINE_ENVIRONMENT = {
    "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
    "FREEFALL_CLOUD": "0", "FREEFALL_MODELS_OFFLINE": "1",
}
OVERRIDE_VARIABLES = (
    "FREEFALL_SELECTOR_MODEL", "CHE_SELECTOR_MODEL", "FREEFALL_SELECTOR_ADAPTER", "CHE_SELECTOR_ADAPTER",
    "FREEFALL_PREFILTER", "CHE_PREFILTER", "FREEFALL_K", "CHE_K", "FREEFALL_MODELS_URL", "CHE_MODELS_URL",
    "CHE_CLOUD", "CHE_MODELS_OFFLINE",
)


@dataclass(frozen=True)
class ModelFolders:
    selector: Path
    prefilter: Path


@dataclass(frozen=True)
class Request:
    language: str
    command: str
    target_label: str
    accepted_labels: tuple[str, ...] = ()


REQUESTS = (
    Request("en", "Press Print", "Print"), Request("en", "Click Move", "Move"),
    Request("en", "Tap Back", "Back"), Request("en", "Press Copy", "Copy"),
    Request("en", "Click the Close button", "Close"), Request("en", "Press Cancel", "Cancel"),
    Request("es", "Presioná Ayuda", "Help"), Request("es", "Tocá Vista previa", "Preview"),
    Request("es", "Hacé clic en Buscar", "Find"), Request("es", "Presioná Exportar", "Export"),
    Request("es", "Dale a Opciones", "Options"), Request("es", "Presioná Actualizar", "Refresh"),
)


class SelectorCall(Protocol):
    ms_first_token: float | None
    ms_prefilter: float
    ms_total: float


class Selector(Protocol):
    last: SelectorCall

    def prime(self, snapshot: Snapshot) -> float:
        """Prepare the selector for a screen before its commands."""

    def plan(self, language: str, transcript: str, snapshot: Snapshot,
             history: list[str]) -> Iterator[Action]:
        """Yield the actions chosen for one command on one snapshot."""


SelectorFactory = Callable[[ModelFolders], Selector]


def build_selector(folders: ModelFolders) -> Selector:
    """Load the packaged selector and prefilter from local folders with no downloads."""
    validate_models_folder(folders.selector.parent)
    force_offline_environment(os.environ)
    from action.mlx_selector import MLXSelector
    from action.prefilter import Prefilter

    prefilter = Prefilter(str(folders.prefilter))
    return MLXSelector(str(folders.selector), adapter=None, prefilter=prefilter)


@dataclass(frozen=True)
class RequestOutcome:
    language: str
    is_correct: bool
    is_abstention: bool
    first_token_ms: float | None
    prefilter_ms: float
    decision_ms: float


@dataclass(frozen=True)
class SizeSummary:
    filler_count: int
    button_count: int
    languages: dict[str, dict[str, int | float]]
    timings: dict[str, float | None]


@dataclass(frozen=True)
class SmokeReport:
    repeats: int
    warm_up_runs: int
    initial_cold: dict[str, float | None]
    warm_up: dict[str, float | None]
    sizes: dict[str, SizeSummary]


def synthetic_snapshot(filler_count: int, mixed_labels: bool = False) -> Snapshot:
    """Build the reproducible screen with the fixed buttons and File N fillers."""
    if filler_count < 0:
        raise ValueError("filler_count must not be negative")

    elements = [Element(id=index, role="AXButton", kind="button", label=label)
                for index, label in enumerate(BUTTON_LABELS, start=1)]
    filler_start = len(elements) + 1
    fillers = [Element(id=filler_start + offset, role="AXButton", kind="button",
                       label=_filler_label(offset, mixed_labels))
               for offset in range(filler_count)]

    return Snapshot(app={"name": "Freefall"}, window="Selector smoke", elements=elements + fillers)


def _filler_label(offset: int, mixed_labels: bool) -> str:
    if mixed_labels and offset % MIXED_LABEL_EVERY == 0:
        return MIXED_LABEL_TEMPLATE.format(index=offset)

    return f"File {offset + 1}"


def validate_models_folder(models_folder: Path) -> ModelFolders:
    """Check the packaged selector and prefilter files exist before MLX loads them."""
    root = Path(models_folder)
    missing = [f"{part}/{name}" for part in MODEL_PARTS for name in MODEL_FILES
               if not (root / part / name).is_file()]
    if missing:
        raise ValueError("--models is missing local files: " + ", ".join(missing))

    return ModelFolders(root / "selector", root / "prefilter")


def force_offline_environment(environment: MutableMapping[str, str]) -> None:
    """Force offline flags and remove selector overrides before MLX is imported."""
    for name in OVERRIDE_VARIABLES:
        environment.pop(name, None)
    environment.update(OFFLINE_ENVIRONMENT)


def is_abstention(actions: Sequence[Action]) -> bool:
    """Whether the reply was wait or produced no actions at all."""
    return not actions or all(action.verb == "wait" for action in actions)


def is_correct_target(actions: Sequence[Action], snapshot: Snapshot, request: Request) -> bool:
    """Whether the reply pressed one accepted target with optional trailing done."""
    if not actions or len(actions) > 2 or actions[0].line() != f"press #{actions[0].target}":
        return False
    if len(actions) == 2 and actions[1].line() != "done":
        return False

    element = snapshot.get(actions[0].target) if actions[0].target is not None else None
    if element is None:
        return False

    accepted = {_label_key(label) for label in (request.accepted_labels or (request.target_label,))}
    return _label_key(element.label) in accepted


def measure_request(selector: Selector, snapshot: Snapshot, request: Request) -> RequestOutcome:
    """Run one selector plan without executing actions and score its target."""
    actions = list(selector.plan(request.language, request.command, snapshot, []))
    call = selector.last
    return RequestOutcome(
        request.language,
        is_correct_target(actions, snapshot, request),
        is_abstention(actions),
        None if call.ms_first_token is None else float(call.ms_first_token),
        float(call.ms_prefilter),
        float(call.ms_total),
    )


def run_smoke(models_folder: Path, repeats: int = DEFAULT_REPEATS,
               selector_factory: SelectorFactory = build_selector,
               mixed_labels: bool = False) -> SmokeReport:
    """Run the synthetic bilingual requests over both filler sizes with plan only."""
    if repeats < 1:
        raise ValueError("repeats must be at least one")

    folders = validate_models_folder(models_folder)
    selector = selector_factory(folders)
    snapshots = {count: synthetic_snapshot(count, mixed_labels=mixed_labels) for count in FILLER_COUNTS}
    first_snapshot = snapshots[FILLER_COUNTS[0]]
    selector.prime(first_snapshot)
    initial_cold = _timing_fields(measure_request(selector, first_snapshot, REQUESTS[0]))
    warm_up = _timing_fields(measure_request(selector, first_snapshot, REQUESTS[0]))
    sizes = {}
    for filler_count in FILLER_COUNTS:
        snapshot = snapshots[filler_count]
        if filler_count != FILLER_COUNTS[0]:
            selector.prime(snapshot)
        outcomes = [measure_request(selector, snapshot, request)
                    for _ in range(repeats) for request in REQUESTS]
        languages = {language: _summarize_language(language, outcomes) for language in LANGUAGES}
        timings = _summarize_timings(outcomes)
        sizes[str(filler_count)] = SizeSummary(filler_count, len(BUTTON_LABELS) + filler_count, languages, timings)

    return SmokeReport(repeats, WARM_UP_RUNS, initial_cold, warm_up, sizes)


def main(argv: Sequence[str] | None = None, *, selector_factory: SelectorFactory = build_selector) -> int:
    """Print the aggregate smoke summary as JSON without executing any action."""
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.selector_smoke",
        description="Run a reproducible offline smoke test of a packaged local selector.",
    )
    parser.add_argument("--models", required=True, help="folder with local selector and prefilter folders")
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS, help="measured passes over each size")
    parser.add_argument("--mixed-labels", action="store_true",
                        help="replace every 20th filler with a realistic long project label")
    arguments = parser.parse_args(argv)
    if arguments.repeats < 1:
        parser.error("--repeats must be at least 1")
    try:
        report = run_smoke(Path(arguments.models), arguments.repeats, selector_factory,
                           mixed_labels=arguments.mixed_labels)
    except ValueError as error:
        parser.error(str(error))

    print(json.dumps(asdict(report), ensure_ascii=False))
    return 0


def _summarize_language(language: str, outcomes: Sequence[RequestOutcome]) -> dict[str, int | float]:
    selected = [outcome for outcome in outcomes if outcome.language == language]
    count = len(selected)
    correct = sum(outcome.is_correct for outcome in selected)
    abstentions = sum(outcome.is_abstention for outcome in selected)
    return {"requests": count, "correct": correct, "accuracy": round(correct / count, 4),
            "abstentions": abstentions, "abstention_rate": round(abstentions / count, 4)}


def _summarize_timings(outcomes: Sequence[RequestOutcome]) -> dict[str, float | None]:
    first_tokens = [outcome.first_token_ms for outcome in outcomes if outcome.first_token_ms is not None]
    prefilter_values = [outcome.prefilter_ms for outcome in outcomes]
    decision_values = [outcome.decision_ms for outcome in outcomes]
    return {
        "first_token_p50_ms": percentile(first_tokens, P50_PERCENT),
        "first_token_p95_ms": percentile(first_tokens, P95_PERCENT),
        "prefilter_p50_ms": percentile(prefilter_values, P50_PERCENT),
        "prefilter_p95_ms": percentile(prefilter_values, P95_PERCENT),
        "decision_p50_ms": percentile(decision_values, P50_PERCENT),
        "decision_p95_ms": percentile(decision_values, P95_PERCENT),
    }


def _timing_fields(outcome: RequestOutcome) -> dict[str, float | None]:
    return {"first_token_ms": outcome.first_token_ms, "prefilter_ms": outcome.prefilter_ms,
            "decision_ms": outcome.decision_ms}


def _label_key(label: str) -> str:
    return fold(label.rsplit(" > ", 1)[-1]).strip()


if __name__ == "__main__":
    raise SystemExit(main())
