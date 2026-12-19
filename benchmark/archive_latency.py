from __future__ import annotations

import os
import random
import tempfile
import time
from dataclasses import dataclass

from tools.packaging.archives import LEGACY_EXTREME_PRESET, PRODUCTION_PRESET, build_archive

SEED = 17
TEXT_FILE_COUNT = 12
BINARY_FILE_COUNT = 6
TEXT_FILE_BYTES = 64 * 1024
BINARY_FILE_BYTES = 64 * 1024
BINARY_BLOCK_BYTES = 64
RANDOM_BLOCKS_PER_ZERO_BLOCK = 7
PRESET_NAMES = {
    PRODUCTION_PRESET: "production",
    LEGACY_EXTREME_PRESET: "legacy extreme",
}


@dataclass(frozen=True)
class Measurement:
    preset: int
    seconds: float
    archive_bytes: int


def synthetic_text(seed: int, size: int) -> bytes:
    """Compressible text-like bytes with seeded numeric variation."""
    generator = random.Random(seed)
    lines: list[bytes] = []
    written = 0
    row = 0
    while written < size:
        numbers = " ".join(str(generator.randrange(1_000_000)) for _ in range(8))
        line = f"record {row} module runtime library value {numbers}\n".encode("ascii")
        lines.append(line)
        written += len(line)
        row += 1
    return b"".join(lines)[:size]


def synthetic_binary(seed: int, size: int) -> bytes:
    """Partly compressible binary bytes with seeded random blocks."""
    generator = random.Random(seed)
    blocks: list[bytes] = []
    written = 0
    index = 0
    while written < size:
        is_zero_block = index % (RANDOM_BLOCKS_PER_ZERO_BLOCK + 1) == 0
        block = bytes(BINARY_BLOCK_BYTES) if is_zero_block else generator.randbytes(BINARY_BLOCK_BYTES)
        blocks.append(block)
        written += len(block)
        index += 1
    return b"".join(blocks)[:size]


def write_file(path: str, content: bytes) -> None:
    """Write `content` to `path`."""
    with open(path, "wb") as file:
        file.write(content)


def write_synthetic_tree(root: str) -> int:
    """Write deterministic synthetic files under `root`, returning their total bytes."""
    modules = os.path.join(root, "lib", "python3.12")
    binaries = os.path.join(root, "bin")
    os.makedirs(modules, exist_ok=True)
    os.makedirs(binaries, exist_ok=True)

    total_bytes = 0
    for index in range(TEXT_FILE_COUNT):
        content = synthetic_text(SEED + index, TEXT_FILE_BYTES)
        write_file(os.path.join(modules, f"module-{index:02d}.py"), content)
        total_bytes += len(content)

    for index in range(BINARY_FILE_COUNT):
        content = synthetic_binary(SEED + TEXT_FILE_COUNT + index, BINARY_FILE_BYTES)
        write_file(os.path.join(binaries, f"binary-{index:02d}"), content)
        total_bytes += len(content)

    return total_bytes


def measure(root: str, archive: str, preset: int) -> Measurement:
    """Build `archive` from `root` with `preset` and record its elapsed time and size."""
    started = time.perf_counter()
    build_archive(root, archive, preset=preset)
    seconds = time.perf_counter() - started
    return Measurement(preset, seconds, os.path.getsize(archive))


def print_measurements(measurements: list[Measurement], source_bytes: int) -> None:
    """Print one row per measurement with elapsed seconds and archive ratio."""
    print(f"{'preset':<16} {'seconds':>10} {'archive_bytes':>14} {'ratio':>8}")
    for measurement in measurements:
        name = PRESET_NAMES.get(measurement.preset, str(measurement.preset))
        ratio = measurement.archive_bytes / source_bytes
        print(f"{name:<16} {measurement.seconds:>10.3f} {measurement.archive_bytes:>14} {ratio:>8.4f}")


def run(workspace: str) -> list[Measurement]:
    """Generate one synthetic tree in `workspace`, build it with both presets and report."""
    root = os.path.join(workspace, "tree")
    source_bytes = write_synthetic_tree(root)

    measurements = []
    for preset in (PRODUCTION_PRESET, LEGACY_EXTREME_PRESET):
        archive = os.path.join(workspace, f"archive-{preset}.tar.xz")
        measurements.append(measure(root, archive, preset))

    print_measurements(measurements, source_bytes)
    return measurements


def main() -> int:
    """Run the archive latency microbenchmark in a temporary folder."""
    with tempfile.TemporaryDirectory(prefix="freefall-archive-") as workspace:
        run(workspace)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
