from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict, replace

from benchmark.paired import validate_run_options
from benchmark.pointer_models_local import (
    DEFAULT_DEVICE,
    DEFAULT_MAX_NEW_TOKENS,
    DEFAULT_SIDE,
    DEVICE_CHOICES,
    LoadOptions,
    require_local_directory,
)
from benchmark.pointer_models_profiles import PROFILES, profile_for
from benchmark.pointer_models_run import (
    MEASURED_RUNS,
    WARM_UP_RUNS,
    BenchmarkSetup,
    run_benchmark,
)
from benchmark.pointer_models_schema import ModelSpec


def _profile_catalog() -> dict[str, dict[str, object]]:
    return {
        model_id: {
            "prompt": profile.prompt,
            "grid": list(profile.grid),
            "is_experimental": profile.is_experimental,
        }
        for model_id, profile in PROFILES.items()
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.pointer_models",
        description="Compare local pointer models offline on paired synthetic scenes.",
    )
    parser.add_argument(
        "--model",
        action="append",
        nargs="+",
        metavar="MODEL",
        help="MODEL_ID=LOCAL_DIRECTORY or MODEL_ID LOCAL_DIRECTORY; repeat for each model",
    )
    parser.add_argument(
        "--runs", type=int, default=None,
        help=f"measured runs per scene target (default: {MEASURED_RUNS})",
    )
    parser.add_argument("--warm-up", type=int, default=None, help=f"warm-up passes (default: {WARM_UP_RUNS})")
    parser.add_argument("--side", type=int, default=None, help=f"pointer image side (default: {DEFAULT_SIDE})")
    parser.add_argument(
        "--max-new-tokens",
        type=int,
        default=None,
        help=f"generation token limit (default: {DEFAULT_MAX_NEW_TOKENS})",
    )
    parser.add_argument(
        "--device", choices=DEVICE_CHOICES, default=None,
        help=f"torch device (default: {DEFAULT_DEVICE})",
    )
    parser.add_argument("--list-profiles", action="store_true", help="print the profile catalog and exit")
    parser.add_argument("--json", action="store_true", help="print JSON summary (the default)")
    return parser


def _split_model_argument(group: Sequence[str]) -> tuple[str, str]:
    if len(group) == 1:
        model_id, separator, directory = group[0].partition("=")
        if not separator or not model_id.strip() or not directory.strip():
            raise ValueError("each --model must be MODEL_ID=LOCAL_DIRECTORY")
        return model_id.strip(), directory.strip()
    if len(group) == 2:
        model_id, directory = group
        if not model_id.strip() or not directory.strip():
            raise ValueError("each --model must be MODEL_ID=LOCAL_DIRECTORY or MODEL_ID LOCAL_DIRECTORY")
        return model_id.strip(), directory.strip()
    raise ValueError("each --model must be MODEL_ID=LOCAL_DIRECTORY or MODEL_ID LOCAL_DIRECTORY")


def _parse_model_groups(groups: Sequence[Sequence[str]]) -> tuple[ModelSpec, ...]:
    specs = []
    seen = set()
    for group in groups:
        model_id, raw_directory = _split_model_argument(group)
        profile_for(model_id)
        if model_id in seen:
            raise ValueError(f"duplicate model {model_id!r}")
        seen.add(model_id)
        specs.append(ModelSpec(model_id, require_local_directory(raw_directory)))
    return tuple(specs)


def _selected_options(arguments: argparse.Namespace, base: BenchmarkSetup) -> LoadOptions:
    return LoadOptions(
        side=arguments.side if arguments.side is not None else base.options.side,
        max_new_tokens=(
            arguments.max_new_tokens if arguments.max_new_tokens is not None else base.options.max_new_tokens
        ),
        device=arguments.device if arguments.device is not None else base.options.device,
    )


def main(argv: Sequence[str] | None = None, *, setup: BenchmarkSetup | None = None) -> int:
    """Print the offline pointer model comparison summary as JSON and return its status."""
    parser = _build_parser()
    arguments = parser.parse_args(argv)
    if arguments.list_profiles:
        print(json.dumps(_profile_catalog(), ensure_ascii=False, indent=2))
        return 0
    base = setup if setup is not None else BenchmarkSetup()
    try:
        runs, warm_up_runs = validate_run_options(
            arguments.runs if arguments.runs is not None else base.runs,
            arguments.warm_up if arguments.warm_up is not None else base.warm_up_runs,
        )
        options = _selected_options(arguments, base)
        models = _parse_model_groups(arguments.model) if arguments.model else base.models
        selected = replace(base, models=models, runs=runs, warm_up_runs=warm_up_runs, options=options)
    except ValueError as error:
        parser.exit(2, f"{parser.prog}: error: {error}\n")
    try:
        summary = run_benchmark(selected)
    except (ImportError, OSError, ValueError, RuntimeError) as error:
        parser.exit(2, f"{parser.prog}: error: {error}\n")
    print(json.dumps(asdict(summary), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
