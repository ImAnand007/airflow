import threading
from collections.abc import Callable

from runtime import localdraft, me
from runtime.axtree import Snapshot
from runtime.fast import READY
from runtime.live import LiveCommand

from tests.support.live_fakes import FakeExecutor, FakeRouter, FakeSession

OPEN_NOTES = 'open_app "Notes"'
TABLE = {"open notes": [(0, "open", READY, OPEN_NOTES, "open notes")]}
SAFARI_FRONT = {"bundle_id": "com.apple.Safari", "name": "Safari", "path": "/Fake/Safari.app", "pid": 1}
NOTES_FRONT = {"bundle_id": "com.apple.Notes", "name": "Notes", "path": "/Fake/Notes.app", "pid": 2}


class PrimeBrain:
    def __init__(self) -> None:
        self.primed: list[Snapshot] = []

    def prime(self, snapshot: Snapshot) -> None:
        self.primed.append(snapshot)


class ReadCommand(LiveCommand):
    def __init__(self, session: FakeSession, snapshot: Snapshot, reader_gate: threading.Event | None = None,
                 executor: FakeExecutor | None = None) -> None:
        self.snapshot = snapshot
        self.entered = threading.Event()
        self.reader_gate = reader_gate
        super().__init__(session, executor or FakeExecutor(), router=FakeRouter(TABLE), log=lambda *_: None,
                         decide=lambda note: None, vault_factory=lambda: me.Vault(profile_data={}))

    def _read_front(self, menus: bool) -> Snapshot:
        self.entered.set()
        if self.reader_gate is not None:
            self.reader_gate.wait(2)
        return self.snapshot


class GatedFrontReader:
    def __init__(self, fronts: list[dict], gate: threading.Event) -> None:
        self.fronts = fronts
        self.gate = gate
        self.entered = threading.Event()
        self.calls = 0

    def front(self) -> dict:
        call = self.calls
        self.calls += 1
        if call == 0:
            self.entered.set()
            self.gate.wait(2)
        return self.fronts[min(call, len(self.fronts) - 1)]


class FrontReadCommand(LiveCommand):
    def __init__(self, session: FakeSession, snap: Snapshot) -> None:
        self.snapshot = snap
        self.url = "https://example.test/page"
        self.window: tuple[object, int] = (object(), 7)
        self.window_reads = 0
        self.url_reads = 0
        self.front_reads = 0
        super().__init__(session, FakeExecutor(), router=FakeRouter(TABLE), log=lambda *_: None,
                         decide=lambda note: None, vault_factory=lambda: me.Vault(profile_data={}))

    def _front_window(self) -> tuple[object, int]:
        self.window_reads += 1
        return self.window

    def _front_url(self) -> str | None:
        self.url_reads += 1
        return self.url

    def _read_front(self, menus: bool) -> Snapshot:
        self.front_reads += 1
        return self.snapshot


class BlockingExecutor(FakeExecutor):
    def __init__(self, entered: threading.Event, release: threading.Event) -> None:
        super().__init__()
        self.entered, self.release = entered, release

    def run(self, action, snap, lang, wait=True):
        self.entered.set()
        self.release.wait(2)
        return super().run(action, snap, lang, wait)


def snapshot(pid: int = 1, window: str = "Bariloche") -> Snapshot:
    return Snapshot(app={"bundle_id": "com.apple.Notes", "name": "Notes", "pid": pid}, window=window)


def fill_context(command: LiveCommand, snap: Snapshot) -> None:
    command.pre_snap = snap
    command.pre_names = ("Bariloche",)
    command.pre_heard = (None, 0)
    command.pre_read = localdraft.PreRead(None, 1, 2, 1, "Notes", 7)
    command.drafted_by_sight = True
    command._lesson_allowed = True


def assert_context_cleared(command: LiveCommand) -> None:
    assert command.pre_snap is None
    assert command.pre_names == ()
    assert command.pre_heard == (None, 0)
    assert command.pre_read is None
    assert command.drafted_by_sight is False
    assert command._lesson_allowed is False


def make_command(window: str = "Bariloche", reader_gate: threading.Event | None = None,
                 executor: FakeExecutor | None = None) -> ReadCommand:
    session = FakeSession()
    session.brain = PrimeBrain()
    return ReadCommand(session, snapshot(window=window), reader_gate=reader_gate, executor=executor)


def assert_late_read_does_not_restore_context(end_command: Callable[[LiveCommand], object]) -> None:
    gate = threading.Event()
    command = make_command("Other", gate)
    reader = threading.Thread(target=command.speech_started, daemon=True)
    try:
        reader.start()
        assert command.entered.wait(2)

        end_command(command)
        gate.set()
        reader.join(2)

        assert not reader.is_alive()
        assert_context_cleared(command)
    finally:
        gate.set()
        command.close()


def test_finish_clears_the_speculative_context_after_the_report_is_built() -> None:
    command = make_command()
    fill_context(command, command.snapshot)
    try:
        report = command.finish("open notes", "en")

        assert report.finished and [entry["line"] for entry in report.actions] == [OPEN_NOTES]
        assert_context_cleared(command)
    finally:
        command.close()


def test_cancel_clears_the_speculative_context() -> None:
    command = make_command()
    fill_context(command, command.snapshot)
    try:
        command.cancel()

        assert_context_cleared(command)
    finally:
        command.close()


def test_a_late_read_after_finish_does_not_restore_the_context() -> None:
    assert_late_read_does_not_restore_context(lambda command: command.finish("open notes", "en"))


def test_a_late_read_after_cancel_does_not_restore_the_context() -> None:
    assert_late_read_does_not_restore_context(lambda command: command.cancel())


def make_front_command(fronts: list[dict], gate: threading.Event) -> tuple[FrontReadCommand, GatedFrontReader,
                                                                             PrimeBrain]:
    session = FakeSession()
    brain = PrimeBrain()
    session.brain = brain
    reader = GatedFrontReader(fronts, gate)
    session.reader = reader
    return FrontReadCommand(session, snapshot()), reader, brain


def assert_retired_front_read_is_discarded(end_command: Callable[[LiveCommand], object]) -> None:
    gate = threading.Event()
    command, reader, brain = make_front_command([SAFARI_FRONT], gate)
    command.site, command.site0 = "https://before.test/", "https://before0.test/"
    command.ex.browser = "/Fake/Before.app"
    worker = threading.Thread(target=command.speech_started, daemon=True)
    try:
        worker.start()
        assert reader.entered.wait(2)

        end_command(command)
        gate.set()
        worker.join(2)

        assert not worker.is_alive()
        assert reader.calls == 1
        assert command.window_reads == 0
        assert command.url_reads == 0
        assert command.front_reads == 0
        assert brain.primed == []
        assert command.site == "https://before.test/"
        assert command.site0 == "https://before0.test/"
        assert command.ex.browser == "/Fake/Before.app"
        assert command._lesson_allowed is False
    finally:
        gate.set()
        command.close()


def test_close_during_the_front_read_does_not_publish_the_stale_context() -> None:
    assert_retired_front_read_is_discarded(lambda command: command.close())


def test_cancel_during_the_front_read_does_not_publish_the_stale_context() -> None:
    assert_retired_front_read_is_discarded(lambda command: command.cancel())


def test_another_command_during_the_front_read_keeps_its_own_context() -> None:
    gate = threading.Event()
    command, reader, brain = make_front_command([SAFARI_FRONT, NOTES_FRONT], gate)
    command.site, command.site0 = "https://before.test/", "https://before0.test/"
    command.ex.browser = "/Fake/Before.app"
    worker = threading.Thread(target=command.speech_started, daemon=True)
    try:
        worker.start()
        assert reader.entered.wait(2)

        command.speech_started()
        gate.set()
        worker.join(2)

        assert not worker.is_alive()
        assert reader.calls == 2
        assert command.site is None
        assert command.site0 is None
        assert command.ex.browser == "/Fake/Before.app"
        assert command.pre_snap is command.snapshot
        assert brain.primed == [command.snapshot]
        assert command.window_reads == 2
        assert command.url_reads == 0
        assert command.front_reads == 1
    finally:
        gate.set()
        command.close()


def test_finishing_an_utterance_does_not_clear_a_newer_context(background_off) -> None:
    entered, release = threading.Event(), threading.Event()
    command = make_command(executor=BlockingExecutor(entered, release))
    fill_context(command, snapshot())
    finished = threading.Event()
    worker = threading.Thread(target=lambda: (command.finish("open notes", "en"), finished.set()), daemon=True)
    try:
        worker.start()
        assert entered.wait(2)

        command.speech_started()
        newer_read = command.pre_read
        release.set()
        assert finished.wait(2)
        worker.join(2)

        assert command.pre_snap is command.snapshot
        assert command.pre_names == command._grounded_names_of(command.snapshot)
        assert command.pre_read is newer_read
    finally:
        release.set()
        command.close()
