from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

MAXIMUM_LINES = 300
BASELINE_PATH = Path("tools/checks/sizes.json")
VENDOR_PREFIX = "vendor/"


class SizeControlError(Exception):
    """Raised when the size check cannot read its inputs."""


@dataclass(frozen=True)
class Finding:
    source: str
    reason: str

    def describe(self) -> str:
        """Format the finding for terminal output."""
        return f"{self.source}: {self.reason}"


def is_valid_source_path(relative_path: str) -> bool:
    """Return whether a relative path is a covered tracked Python source."""
    if not relative_path.endswith(".py") or relative_path.startswith(VENDOR_PREFIX):
        return False
    if "\\" in relative_path:
        return False
    path = PurePosixPath(relative_path)
    if path.as_posix() != relative_path or path.is_absolute():
        return False
    return "." not in path.parts and ".." not in path.parts


def parse_tracked_sources(output: bytes) -> list[str]:
    """Return sorted covered Python paths from NUL-separated git output."""
    try:
        names = [raw.decode("utf-8") for raw in output.split(b"\0") if raw]
    except UnicodeDecodeError as error:
        raise SizeControlError("tracked file names are not valid UTF-8") from error
    return sorted(name for name in names if is_valid_source_path(name))


def list_tracked_sources(root: Path) -> list[str]:
    """List committed Python sources under the repository root."""
    completed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise SizeControlError("git ls-files failed")
    return parse_tracked_sources(completed.stdout)


def parse_baseline(raw: object) -> dict[str, int]:
    """Validate decoded baseline JSON mapping relative paths to line limits."""
    if not isinstance(raw, dict):
        raise SizeControlError("baseline must be a JSON object")
    entries: dict[str, int] = {}
    for path, limit in raw.items():
        if not isinstance(path, str) or not is_valid_source_path(path):
            raise SizeControlError(f"invalid baseline source path: {path!r}")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit <= MAXIMUM_LINES:
            raise SizeControlError(f"invalid baseline limit for {path}: {limit!r}")
        entries[path] = limit
    return entries


def load_baseline(path: Path) -> dict[str, int]:
    """Load and validate the checked-in baseline file."""
    if not path.is_file():
        raise SizeControlError(f"baseline not found: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SizeControlError(f"cannot read baseline {path}: {error}") from error
    return parse_baseline(raw)


def serialize_baseline(entries: Mapping[str, int]) -> str:
    """Render a deterministic baseline JSON document."""
    return json.dumps(dict(entries), indent=2, sort_keys=True) + "\n"


def count_lines(path: Path) -> int:
    """Count physical lines in a Python source file."""
    return len(path.read_text(encoding="utf-8").splitlines())


def measure_sources(root: Path, sources: Sequence[str]) -> dict[str, int]:
    """Measure line counts for tracked sources relative to the root."""
    measurements: dict[str, int] = {}
    for source in sources:
        measurements[source] = count_lines(root / source)
    return measurements


def find_increase_findings(
    line_counts: Mapping[str, int], baseline: Mapping[str, int]
) -> list[Finding]:
    """Return findings for new or growing files above the maximum."""
    findings: list[Finding] = []
    for source in sorted(line_counts):
        line_count = line_counts[source]
        if line_count <= MAXIMUM_LINES:
            continue
        limit = baseline.get(source)
        if limit is None:
            findings.append(
                Finding(source, f"{line_count} lines exceeds the {MAXIMUM_LINES} line limit")
            )
        elif line_count > limit:
            findings.append(Finding(source, f"grew to {line_count} lines (baseline allows {limit})"))
    return findings


def find_stale_baseline_findings(
    line_counts: Mapping[str, int], baseline: Mapping[str, int]
) -> list[Finding]:
    """Return findings for baseline entries that are no longer oversized."""
    findings: list[Finding] = []
    for source in sorted(baseline):
        if source not in line_counts:
            findings.append(Finding(source, "baseline entry is not a tracked source"))
        elif line_counts[source] <= MAXIMUM_LINES:
            reason = f"baseline entry is stale: {line_counts[source]} lines fit the limit"
            findings.append(Finding(source, reason))
    return findings


def check_counts(
    line_counts: Mapping[str, int], baseline: Mapping[str, int]
) -> list[Finding]:
    """Return every source-size policy violation in path order."""
    findings = find_increase_findings(line_counts, baseline)
    findings.extend(find_stale_baseline_findings(line_counts, baseline))
    return sorted(findings, key=lambda finding: finding.source)


def reduce_baseline(
    line_counts: Mapping[str, int], baseline: Mapping[str, int]
) -> tuple[dict[str, int], list[Finding]]:
    """Build an exact reduced baseline, refusing new or grown oversized files."""
    findings = find_increase_findings(line_counts, baseline)
    if findings:
        return {}, findings
    reduced = {
        source: line_counts[source]
        for source in sorted(line_counts)
        if line_counts[source] > MAXIMUM_LINES
    }
    return reduced, []


def print_reduced_baseline(
    line_counts: Mapping[str, int], baseline: Mapping[str, int]
) -> int:
    """Print a reduced baseline or report why it cannot be reduced."""
    reduced, findings = reduce_baseline(line_counts, baseline)
    if findings:
        for finding in findings:
            print(finding.describe(), file=sys.stderr)
        return 1
    sys.stdout.write(serialize_baseline(reduced))
    return 0


def parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse command line arguments for the size check."""
    parser = argparse.ArgumentParser(
        description="Check Python source sizes against the checked-in ratchet."
    )
    parser.add_argument(
        "root",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="repository root to check",
    )
    parser.add_argument(
        "--print-baseline",
        action="store_true",
        help="print the exact reduced baseline without writing it",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the source-size ratchet check."""
    arguments = parse_arguments(argv)
    root = arguments.root.resolve()
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2
    try:
        sources = list_tracked_sources(root)
        baseline = load_baseline(root / BASELINE_PATH)
        line_counts = measure_sources(root, sources)
    except (SizeControlError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if arguments.print_baseline:
        return print_reduced_baseline(line_counts, baseline)
    findings = check_counts(line_counts, baseline)
    for finding in findings:
        print(finding.describe())
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
