from __future__ import annotations

from runtime import look
from runtime.actions import parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.longtask import Budget
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session


class Planner:
    cloud = True
    sees_content = True

    def __init__(self, replies, cost=0.0):
        self.replies, self.turns, self.last, self.cost = list(replies), [], Call(), cost

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        self.turns.append({"picture": picture, "history": list(history), "transcript": transcript, "snap": snap,
                           "notes": list(notes or [])})
        self.last = Call(provider="fake", model="fake", cost_usd=self.cost)
        yield from parse(self.replies.pop(0) if self.replies else "done")


class Selector:
    cloud = False

    def __init__(self, reply):
        self.reply, self.last = reply, Call()

    def plan(self, lang, transcript, snap, history):
        yield from parse(self.reply)


class Hands:
    dry_run = False

    def __init__(self):
        self.stop, self.ran = StopFlag(), []

    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())
        return Result(DONE, action.line())


class Quiet:
    def __init__(self):
        self.pumped = []

    def pump(self, seconds):
        self.pumped.append(seconds)


class BusyReader:
    """A reader whose window read fails, with the `ax` backend every real reader carries."""

    def __init__(self) -> None:
        self.pumped: list[float] = []
        self.ax = self

    def pump(self, seconds: float) -> None:
        self.pumped.append(seconds)

    def app_element(self, pid: int) -> object:
        return None

    def attr_raw(self, handle: object, name: str) -> object:
        return None

    def front(self) -> dict[str, object]:
        return {"name": "Other", "bundle_id": "com.example.other", "pid": 99}

    def window(self, pid: int, limits: object) -> tuple[dict, dict]:
        return {"title": "A private note"}, {"error": "cannot complete"}

    def menu_tree(self, pid: int, limits: object) -> tuple[dict, dict]:
        return {}, {}


def board() -> Snapshot:
    return Snapshot(app={"name": "Chrome", "bundle_id": "com.google.Chrome", "pid": 3}, window="Chess", elements=[
        Element(i, "AXButton", "button", f"Control {i}", frame=[10.0 * i, 10.0, 30.0, 30.0], handle=f"b{i}") for i in range(1, 12)])


class BoardSession(Session):
    seeing = False
    advancing = True
    watches = None
    generation = settle_s = 0
    log = staticmethod(lambda message: None)

    def __init__(self, brain: Planner | Selector, rounds: int = 3) -> None:
        self.brain, self.ex, self.reader = brain, Hands(), Quiet()
        self.max_rounds = rounds

    def _budget(self, rounds: int) -> Budget:
        limits = {"rounds": 40, "pictures": 40, "longest_s": 600, "most_usd": 0.5, "wait_s": 0.25, "most_waits": 3}
        return Budget(rounds, self.max_pictures, limits=limits)

    def _read_front(self, heard: object) -> Snapshot:
        shown = board()
        shown.texts = [f"Counter: {len(self.ex.ran) if self.advancing else 0}"]
        return shown

    def _window_only(self) -> Snapshot:
        return self._read_front(None)

    def _picture_enabled(self) -> bool:
        return self.seeing

    def _take_picture(self, snapshot: Snapshot) -> look.Picture:
        return look.Picture("data:image/jpeg;base64,AAAA", 1, 600, 400, 1.0)

    def _where(self, snapshot: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        return None
