from __future__ import annotations

from collections.abc import Callable

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.effects import Effect
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Session

APP = {"name": "X", "bundle_id": "x", "pid": 7}
BROWSER_APP = {"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 8}
PAGE_URL = "https://example.com/bread"


class Brain:
    cloud = True
    sees_content = True

    def __init__(self, replies: list[str]) -> None:
        self.replies, self.snaps, self.last = list(replies), [], Call()

    def plan(self, lang, transcript, snap, history, notes=None):
        self.snaps.append(snap)
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class Hands:
    dry_run = False

    def __init__(self, effect: Effect | None = None) -> None:
        self.stop, self.ran, self.labels = StopFlag(), [], []
        self.effect = effect

    def run(self, action: Action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        self.ran.append(action.line())
        target = snap.get(action.target) if action.target is not None else None
        self.labels.append(target.label if target is not None else "")

        return Result(DONE, action.line(), effect=self.effect)


class Reader:
    def __init__(self) -> None:
        self.pumps, self.front_app, self.ax = [], APP, self
        self.seconds = 0.0

    def pump(self, seconds: float) -> None:
        self.pumps.append(round(seconds, 6))
        self.seconds += seconds

    def advance(self, seconds: float) -> None:
        self.seconds += seconds

    def menu_tree(self, pid: int, limits: object) -> tuple[dict, dict]:
        return {}, {}

    def front(self) -> dict[str, object]:
        return self.front_app


class Watch:
    def __init__(self, says: str = "quiet", *, alive: bool = True,
                 sleeps: tuple[float, ...] = (), fail: bool = False,
                 cost: float = 0.0, clock: Callable[[float], None] | None = None) -> None:
        self.says, self.alive, self.sleeps, self.fail = says, alive, sleeps, fail
        self.cost, self.clock = cost, clock
        self.asked: list[tuple[int, float, float, float]] = []

    def mark(self) -> int:
        return 11

    def settle(self, mark, first_s, quiet_s, timeout_s, sleep):
        self.asked.append((mark, first_s, quiet_s, timeout_s))
        if self.fail:
            raise RuntimeError("watch failed")
        if self.cost and self.clock is not None:
            self.clock(self.cost)
        for seconds in self.sleeps:
            sleep(seconds)
        return self.says


class StoppableWatch(Watch):
    def __init__(self, says: str = "quiet", *, sleeps: tuple[float, ...] = (),
                 fail: bool = False) -> None:
        super().__init__(says, sleeps=sleeps, fail=fail)
        self.stop_arguments: list[Callable[[], bool] | None] = []

    def settle(self, mark, first_s, quiet_s, timeout_s, sleep, stopped=None):
        self.stop_arguments.append(stopped)
        self.asked.append((mark, first_s, quiet_s, timeout_s))
        if self.fail:
            raise RuntimeError("watch failed")
        for seconds in self.sleeps:
            sleep(seconds)
        return self.says


class Watches:
    def __init__(self, watch: Watch) -> None:
        self.one, self.pids = watch, []

    def watch(self, pid: int) -> Watch:
        self.pids.append(pid)
        return self.one


def snapshot(app: dict | None = None, labels: tuple[str, ...] = ("Ok",)) -> Snapshot:
    elements = [Element(i + 1, "AXButton", "button", label, handle=f"h{i}") for i, label in enumerate(labels)]
    return Snapshot(app=dict(APP if app is None else app), window="Window", elements=elements)


class ReplanSession(Session):
    def __init__(self, brain, hands, reader, *, watch: Watch | None = None, app: dict | None = None,
                 url: str | None = None, snapshots: list[Snapshot] | None = None,
                 settle_s: float = 0.35, max_rounds: int = 6) -> None:
        watches = None if watch is None else Watches(watch)
        super().__init__(brain, hands, reader, max_rounds=max_rounds, settle_s=settle_s,
                         log=lambda *_: None, watch_factory=lambda: watches)
        self.app, self.url = (APP if app is None else app), url
        self.hands = hands
        self.snapshots, self.snapshot_reads, self.on_read = list(snapshots or []), 0, None
        self.monotonic = lambda: reader.seconds

    def _write(self, report) -> None:
        return None

    def _where(self, snap, cloud, front=None) -> str:
        return ""

    def _front_url(self) -> str | None:
        return self.url

    def _read_front(self, heard) -> Snapshot:
        self.snapshot_reads += 1
        if self.snapshots:
            return self.snapshots.pop(0)
        labels = ("Ok",) if not self.hands.ran else ("Ok", "Changed")
        return snapshot(self.app, labels)

    def _window_only(self) -> Snapshot:
        labels = ("Ok",) if not self.hands.ran else ("Ok", "Changed")
        return snapshot(self.app, labels)

    def _read(self, cloud: bool) -> tuple[str, list[str]]:
        if self.on_read is not None:
            self.on_read()
        return "Page text: (test)", ["Title", "test page"]
