from __future__ import annotations

from dataclasses import dataclass, replace
from types import SimpleNamespace

import tests.support.axfakes as F
from runtime import screencache
from runtime.guide import gate
from runtime.realtime.agent import LiveAgent
from runtime.realtime.build import _run, _screen_reader
from runtime.realtime.enums import EventKind
from runtime.realtime.judge import ScreenJudge
from runtime.realtime.perception import LiveObservation
from runtime.realtime.schema import RealtimeEvent
from runtime.stopflag import StopFlag
from tests.realtime.scene import RecordingJudge, Scene
from tests.support.live_fakes import FakeExecutor
from tests.support.perception import FakeScreen
from tests.support.revisions import WINDOW, Reader, Streams, counting_ax


def tool_call(tool: str, arguments: dict, call_id: str = "c1") -> RealtimeEvent:
    return RealtimeEvent(kind=EventKind.TOOL_CALL, call_id=call_id, tool=tool, arguments=arguments)


class Parts:
    def __init__(self, reader: Reader, executor: FakeExecutor, cache: screencache.ScreenCache) -> None:
        self.reader = reader
        self.live = SimpleNamespace(
            ex=executor,
            guide=gate.Guide(executor),
            cloud=None,
            session=SimpleNamespace(watches=cache, brain=object()),
        )
        self.default_lang = "en"
        self.stop_flag = StopFlag()
        self.audio_out = None
        self.warnings: list[str] = []
        self.task = None
        self.events: list[tuple[str, dict[str, str]]] = []

    def _emit(self, kind: str, data: dict[str, str]) -> None:
        self.events.append((kind, data))


@dataclass
class Setup:
    agent: LiveAgent
    scene: Scene
    executor: FakeExecutor
    streams: Streams
    cache: screencache.ScreenCache
    observation: LiveObservation
    reader: Reader
    ax: F.CountingAX


def live_setup() -> Setup:
    streams = Streams()
    cache = screencache.ScreenCache(make_observer=streams)
    executor = FakeExecutor()
    ax = counting_ax()
    reader = Reader(ax)
    parts = Parts(reader, executor, cache)
    fresh_read = _screen_reader(parts, fresh=True)
    scene = Scene([tool_call("find", {"target": "Go"}, "find")])
    judge = ScreenJudge(fresh_read, reader, lambda: scene.judge)
    screen = FakeScreen(enabled=False)
    observation = LiveObservation(screen, parts.stop_flag.is_set, cache)
    deps = replace(scene.deps(), read_screen=judge.read_screen, judge=judge,
                   observation=observation, run=_run(parts, fresh_read, observation))
    agent = LiveAgent(scene.backend, deps)
    return Setup(agent, scene, executor, streams, cache, observation, reader, ax)
