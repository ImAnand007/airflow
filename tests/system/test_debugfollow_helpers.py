import io
import json
from collections.abc import Callable, Sequence
from pathlib import Path

from tools.debug.__main__ import Runtime, main
from tools.debug.reader import LogFollower
from tools.debug.records import RawRow, RowProjector


def fake_project(source: str, raw: RawRow) -> RawRow:
    return {"source": source, "time": raw["t"], "value": raw.get("v")}


def write_rows(path: Path, rows: Sequence[RawRow]) -> None:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.elapsed = 0.0
        self.on_sleep: Callable[[], None] | None = None
        self.should_interrupt = False

    def time(self) -> float:
        return self.now

    def monotonic(self) -> float:
        return self.elapsed

    def sleep(self, seconds: float) -> None:
        if self.should_interrupt:
            raise KeyboardInterrupt
        self.now += seconds
        self.elapsed += seconds
        if self.on_sleep is not None:
            self.on_sleep()


def run_cli(
    arguments: Sequence[str],
    projector: RowProjector = fake_project,
    clock: Clock | None = None,
) -> tuple[int, str, str, Clock]:
    selected_clock = clock if clock is not None else Clock()
    stdout, stderr = io.StringIO(), io.StringIO()
    runtime = Runtime(
        stdout,
        stderr,
        selected_clock.time,
        selected_clock.sleep,
        selected_clock.monotonic,
    )
    code = main(arguments, projector=projector, runtime=runtime)
    return code, stdout.getvalue(), stderr.getvalue(), selected_clock


def rows_from_stdout(stdout: str) -> list[RawRow]:
    return [json.loads(line) for line in stdout.splitlines()]


def poll_values(follower: LogFollower) -> list[object]:
    return [row["value"] for row in follower.poll()]
