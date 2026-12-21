from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from benchmark.frozen.inference import build_report, load_prompt, score_pair

if TYPE_CHECKING:
    from PIL import Image

FrozenRun = Callable[[Path], Sequence[Mapping[str, object]]]


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.frozen",
        description="Run the offline frozen screen probe and compare fixed click policies.",
    )
    parser.add_argument("--directory", type=Path, required=True, help="local watcher model directory")

    return parser


def _execute(directory: Path) -> Sequence[Mapping[str, object]]:
    import torch

    from benchmark.screenprobe.report import evaluate
    from benchmark.watcher.backend import Watcher

    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)

    watcher = Watcher(directory)
    prompt = load_prompt()

    def score(previous: Image.Image, current: Image.Image) -> float:
        return score_pair(watcher, prompt, (previous, current))

    return evaluate(score)


def main(
    argv: Sequence[str] | None = None,
    *,
    run: FrozenRun | None = None,
    output: TextIO | None = None,
) -> int:
    """Run the frozen probe and print its JSON report."""
    arguments = _build_parser().parse_args(argv)
    directory = arguments.directory
    raw_rows = run(directory) if run is not None else _execute(directory)
    report = build_report(raw_rows)
    print(json.dumps(report, ensure_ascii=False, indent=2), file=output)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
