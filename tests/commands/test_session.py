import pytest

from runtime.actions import parse
from runtime.axtree import Element, Snapshot
from runtime.executor import Executor
from runtime.planner import Call
from runtime.progress.tracker import UNVERIFIED
from runtime.safety import AllowAll
from runtime.session import Session
import runtime.session as S


class Brain:
    cloud = False

    def __init__(self, replies):
        self.replies, self.calls, self.last = list(replies), [], Call()

    def plan(self, lang, transcript, snap, history):
        self.calls.append(list(history))
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class Reader:
    def pump(self, s):
        pass


def session(monkeypatch, replies):
    snap = Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1}, elements=[Element(1, "AXButton", "button", "Ok", handle="h")])
    monkeypatch.setattr(S.axtree, "capture", lambda reader: snap)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    brain = Brain(replies)
    return Session(brain, Executor(Reader(), AllowAll(), dry_run=True), Reader(), log=lambda *_: None,
                   watch_factory=lambda: None), brain


def test_done_after_a_window_changing_action_ends_without_another_call(monkeypatch):
    s, brain = session(monkeypatch, ['open_app "Notes"\ndone'])
    rep = s.handle("open notes", "en")
    assert rep.finished and len(brain.calls) == 1


def test_more_lines_after_a_window_changing_action_mean_read_again(monkeypatch):
    s, brain = session(monkeypatch, ['open_app "Notes"\npress #1', "key cmd+n\ndone"])
    rep = s.handle("open notes and make a note", "en")
    assert rep.finished and len(brain.calls) == 2
    assert brain.calls[1] == ['open_app "Notes"']                 # the stale `press #1` was never run


def test_wait_and_repetition_stop_the_command(monkeypatch):
    s, brain = session(monkeypatch, ["wait"])
    rep = s.handle("open the", "en")
    assert rep.waited and not rep.actions and len(brain.calls) == 1
    s, brain = session(monkeypatch, ['open_app "Notes"', 'open_app "Notes"'])
    rep = s.handle("open notes", "en")
    assert rep.finished and rep.repeated and len(brain.calls) == 2


def test_the_fast_path_history_reaches_the_brain(monkeypatch):
    s, brain = session(monkeypatch, ["done"])
    s.handle("abrí el calendario y andá a hoy", "es", history=['open_app "Calendar"'])
    assert brain.calls[0] == ['open_app "Calendar"']


# ------------------------------------------------------------------ several keys in one reply
class Keys:
    """An executor that presses without a Mac and remembers what it pressed."""
    dry_run = False

    def __init__(self):
        from runtime.safety import StopFlag
        self.stop, self.pressed = StopFlag(), []

    def run(self, action, snap, lang, wait=True):
        from runtime.executor import DONE, Result
        self.pressed.append(snap.get(action.target).label)
        return Result(DONE, action.line())


def keypad(labels):
    return Snapshot(app={"name": "Calc", "bundle_id": "calc", "pid": 1}, window="Calc",
                    elements=[Element(i + 1, "AXButton", "button", l, handle=f"h{i}") for i, l in enumerate(labels)])


def test_the_lines_of_one_reply_run_in_a_row_while_the_screen_stays_the_same(monkeypatch):
    snap = keypad(["7", "8", "Sumar", "Es igual a"])
    monkeypatch.setattr(S.axtree, "capture", lambda reader: snap)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    brain, ex = Brain(["press #1\npress #3\npress #2\npress #4\ndone"]), Keys()
    rep = Session(brain, ex, Reader(), log=lambda *_: None, watch_factory=lambda: None).handle("siete más ocho", "es")
    assert ex.pressed == ["7", "Sumar", "8", "Es igual a"] and len(brain.calls) == 1 and rep.finished


def test_a_screen_that_changed_under_the_reply_is_read_again(monkeypatch):
    screens = [keypad(["7", "8", "Sumar"]), keypad(["Cerrar", "Guardar", "Cancelar"])]
    reads = iter(screens)
    monkeypatch.setattr(S.axtree, "capture", lambda reader, **options: next(reads, screens[-1]))
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    brain, ex = Brain(["press #1\npress #2\ndone", "done"]), Keys()
    Session(brain, ex, Reader(), log=lambda *_: None, watch_factory=lambda: None).handle("siete y ocho", "es")
    assert ex.pressed == ["7"] and len(brain.calls) == 2          # #2 is another button now: the brain is asked again


# ------------------------------------------------- waiting on what the app says about itself
class Watch:
    """A stand-in for runtime/screencache.py's Watch: answers what the test scripts."""

    def __init__(self, says, alive=True):
        self.says, self.alive, self.asked = says, alive, []

    def mark(self):
        return 7

    def settle(self, mark, first_s, quiet_s, timeout_s, sleep):
        self.asked.append((mark, first_s, quiet_s, timeout_s))
        if isinstance(self.says, Exception):
            raise self.says
        return self.says


class Watches:
    def __init__(self, watch):
        self.one, self.pids = watch, []

    def watch(self, pid):
        self.pids.append(pid)
        return self.one


def waiting(monkeypatch, says, screens, alive=True):
    """A session whose reads of the window give `screens` in order, and what it did while waiting."""
    snap = Snapshot(app={"name": "X", "bundle_id": "x", "pid": 42}, window="w",
                    elements=[Element(1, "AXButton", "button", "Ok", handle="h")])
    other = Snapshot(app={"name": "X", "bundle_id": "x", "pid": 42}, window="w",
                     elements=[Element(1, "AXButton", "button", "Ok", handle="h"),
                               Element(2, "AXRow", "row", "carpeta sin título", handle="r")])
    watch = Watch(says, alive)
    s = Session(Brain([]), Keys(), Reader(), log=lambda *_: None, watch_factory=lambda: Watches(watch))
    reads, pumps = [], []
    given = [{"same": snap, "other": other}[name] for name in screens]
    s._window_only = lambda: (reads.append(1), given.pop(0) if len(given) > 1 else given[0])[1]
    s.reader.pump = lambda seconds: pumps.append(seconds)
    s.monotonic = lambda: sum(pumps)                     # the settle polls this clock, so a wait costs no real time
    return s, snap, other, watch, reads, pumps


def test_an_app_that_reported_changes_and_went_quiet_costs_one_read_and_no_pause(monkeypatch):
    s, snap, other, watch, reads, pumps = waiting(monkeypatch, "quiet", ["other"])
    heard = s._listen(snap)
    assert heard == (watch, 7) and s.watches.pids == [42]
    assert s._settled(snap, heard) is other
    assert len(reads) == 1 and pumps == []
    assert watch.asked == [(7, 0.3, 0.08, 1.5)]              # the waits of data/fast.yaml


def test_an_app_that_said_nothing_and_shows_the_same_screen_costs_one_read(monkeypatch):
    s, snap, other, watch, reads, pumps = waiting(monkeypatch, "silent", ["same"])
    assert s._settled(snap, s._listen(snap)) is snap
    assert len(reads) == 1 and pumps == []                   # the watch already waited for it to speak


def test_an_app_that_said_nothing_but_changed_is_read_until_two_reads_agree(monkeypatch):
    s, snap, other, watch, reads, pumps = waiting(monkeypatch, "silent", ["other", "other"])
    assert s._settled(snap, s._listen(snap)) is other
    assert len(reads) == 2


def test_an_app_still_reporting_changes_is_read_until_it_stops(monkeypatch):
    s, snap, other, watch, reads, pumps = waiting(monkeypatch, "moving", ["other", "other"])
    assert s._settled(snap, s._listen(snap)) is other
    assert len(reads) == 2


def test_with_nobody_listening_an_untouched_screen_is_read_until_the_budget(monkeypatch):
    s, snap, other, watch, reads, pumps = waiting(monkeypatch, "quiet", ["same", "same"], alive=False)
    assert s._listen(snap) is None                           # a watch that cannot hear is not asked
    assert s._settled(snap, None) is snap                     # the untouched screen is believed unchanged
    assert len(reads) > 2 and sum(pumps) >= s.chain_settle_s + s.chain_confirm_s - 1e-9
    assert watch.asked == []


def test_a_folder_that_shows_up_late_is_seen_by_the_second_look(monkeypatch):
    s, snap, other, watch, reads, pumps = waiting(monkeypatch, "deaf", ["same", "other", "other"])
    assert s._settled(snap, (watch, 7)) is other             # deaf: it could not say, so the screen is read
    assert len(reads) == 3


def test_a_watch_that_fails_is_the_same_as_no_watch(monkeypatch):
    s, snap, other, watch, reads, pumps = waiting(monkeypatch, RuntimeError("gone"), ["same", "same"])
    assert s._settled(snap, (watch, 7)) is snap and len(reads) == 2


def test_nothing_listens_in_a_dry_run_or_without_an_app(monkeypatch):
    s, snap, other, watch, reads, pumps = waiting(monkeypatch, "quiet", ["same"])
    assert s._listen(None) is None
    assert s._listen(Snapshot(app={"name": "X"})) is None
    s.ex.dry_run = True
    assert s._listen(snap) is None


def test_the_watches_are_off_when_the_setting_says_so(monkeypatch):
    monkeypatch.setattr(S, "_WATCHES", [])
    monkeypatch.setattr(S, "_waits", lambda: {"events": False})
    assert S.watches() is None


def test_an_injected_watch_factory_is_used_only_when_not_a_dry_run():
    made = object()
    calls = []

    def watch_factory():
        calls.append(1)
        return made

    reader = Reader()
    dry = Executor(reader, AllowAll(), dry_run=True)
    session = Session(Brain([]), dry, reader, log=lambda *_: None, watch_factory=watch_factory)

    assert session.watches is None and calls == []

    session = Session(Brain([]), Keys(), reader, log=lambda *_: None, watch_factory=watch_factory)

    assert session.watches is made and calls == [1]


# ------------------------------------------------------ one exchange with the planner per task
class TalkingBrain:
    """A cloud planner that takes a conversation and remembers the ones it was given."""
    cloud = True
    sees_content = True

    def __init__(self, replies):
        self.replies, self.given, self.last = list(replies), [], Call()

    def plan(self, lang, transcript, snap, history, notes=None, conversation=None):
        self.given.append(conversation)
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class ConversationSession(Session):
    def _write(self, rep) -> None:
        pass

    def _where(self, snap, cloud, front=None) -> str:
        return ""


def talking(monkeypatch, on: bool, replies):
    snap = Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1}, elements=[Element(1, "AXButton", "button", "Ok", handle="h")])
    monkeypatch.setattr(S.axtree, "capture", lambda reader, *a, **k: snap)
    import runtime.fast as F
    real = F.config
    monkeypatch.setattr(F, "config", lambda: {**real(), "planner_conversation": on})
    brain = TalkingBrain(replies)
    return ConversationSession(brain, Executor(Reader(), AllowAll(), dry_run=True), Reader(), log=lambda *_: None,
                               watch_factory=lambda: None), brain


def test_the_rounds_of_one_request_share_one_conversation(monkeypatch):
    s, brain = talking(monkeypatch, True, ['open_app "Notes"\npress #1', "done"])
    s.handle("open notes and press ok", "en")
    assert len(brain.given) == 2 and brain.given[0] is not None and brain.given[0] is brain.given[1]
    again, other = talking(monkeypatch, True, ["done"])
    again.handle("something else", "en")
    assert other.given[0] is not brain.given[0]               # another request, another exchange


def test_no_conversation_unless_the_setting_asks_for_one(monkeypatch):
    s, brain = talking(monkeypatch, False, ["done"])
    s.handle("open notes", "en")
    assert brain.given == [None]


def test_a_local_brain_or_one_that_takes_none_is_asked_as_before(monkeypatch):
    s, brain = session(monkeypatch, ["done"])                 # Brain.plan takes no conversation
    import runtime.fast as F
    real = F.config
    monkeypatch.setattr(F, "config", lambda: {**real(), "planner_conversation": True})
    rep = s.handle("open notes", "en")
    assert rep.finished and len(brain.calls) == 1


class TalkingHistory:
    """A cloud planner that takes a conversation and remembers the history it was given."""
    cloud = True
    sees_content = True

    def __init__(self, replies):
        self.replies, self.histories, self.last = list(replies), [], Call()

    def plan(self, lang, transcript, snap, history, notes=None, conversation=None):
        self.histories.append(list(history))
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


def test_a_conversation_planner_gets_the_bounded_history_of_a_long_request(monkeypatch):
    snap = Snapshot(app={"name": "X", "bundle_id": "x", "pid": 1}, elements=[Element(1, "AXButton", "button", "Ok", handle="h")])
    monkeypatch.setattr(S.axtree, "capture", lambda reader, *a, **k: snap)
    import runtime.fast as F
    real = F.config
    monkeypatch.setattr(F, "config", lambda: {**real(), "planner_conversation": True})
    brain = TalkingHistory(["long\npress #1", "done"])
    many = [f"press #{i}" for i in range(120)]

    ConversationSession(brain, Executor(Reader(), AllowAll(), dry_run=True), Reader(), log=lambda *_: None,
                        watch_factory=lambda: None).handle("play a game", "en", history=many)

    stalled = brain.histories[1]
    assert stalled != many and stalled[:6] == many[:6]
    assert stalled[6].startswith("(") and stalled[6].endswith("earlier actions are not shown)")


# ----------------------------------------------------------------- the browser the person uses
def test_the_planner_is_told_which_browser_pages_open_in(monkeypatch):
    import runtime.fast as F
    monkeypatch.setattr(F, "default_browser", lambda: "/Applications/Google Chrome.app")
    note = Session._browser_note()
    assert "Google Chrome" in note and "Never open another browser" in note and ".app" not in note


def test_nothing_is_said_when_the_browser_is_not_known(monkeypatch):
    import runtime.fast as F
    monkeypatch.setattr(F, "default_browser", lambda: None)
    assert Session._browser_note() == ""


# ------------------------------------------- a background command whose window was closed
class ClosingTarget:
    """An executor whose target window is gone: the first action finds it closed, as runtime/executor.py does."""
    dry_run = False

    def __init__(self):
        from runtime.safety import StopFlag
        self.stop, self.ran = StopFlag(), []

    def run(self, action, snap, lang, wait=True):
        from runtime import target as command_target
        from runtime.executor import FAILED, Result
        self.ran.append(action.line())
        command_target.mark_closed()
        return Result(FAILED, action.line(), "its window was closed")


def test_a_closed_target_window_ends_the_session_without_reading_the_users_app(monkeypatch):
    from runtime import target as command_target
    read = users_app_reads(monkeypatch)
    brain = Brain(["press #1"] * 6)
    try:
        Session(brain, ClosingTarget(), Reader(), log=lambda *_: None,
                watch_factory=lambda: None).handle("press ok", "en")
    finally:
        command_target.clear()

    assert len(brain.calls) == 1 and len(read) == 1


class CloudBrain(Brain):
    cloud = True


class ClosesAfterActing(ClosingTarget):
    """An executor whose action works, and the target window is closed right after it."""

    def run(self, action, snap, lang, wait=True):
        from runtime import target as command_target
        from runtime.executor import DONE, Result
        self.ran.append(action.line())
        command_target.mark_closed()
        return Result(DONE, action.line())


class Presses(ClosingTarget):
    def run(self, action, snap, lang, wait=True):
        from runtime.executor import DONE, Result
        self.ran.append(action.line())
        return Result(DONE, action.line())


def users_app_reads(monkeypatch, close_on_read=None):
    from runtime import target as command_target
    read, pumped = [], []
    users_app = Snapshot(app={"name": "User", "bundle_id": "user", "pid": 9},
                         elements=[Element(1, "AXButton", "button", "Ok", handle="h")])

    def capture(reader, **options):
        read.append(reader)
        if len(read) == close_on_read:
            command_target.mark_closed()          # what a read finds when the pinned window is gone
        return users_app

    monkeypatch.setattr(S.axtree, "capture", capture)
    monkeypatch.setattr(Session, "_write", lambda self, rep: None)
    monkeypatch.setattr(Session, "monotonic", staticmethod(lambda: sum(pumped)))
    monkeypatch.setattr(Reader, "pump", lambda self, seconds: pumped.append(seconds))
    return read


def test_a_closed_target_window_is_the_reason_the_report_gives(monkeypatch):
    from runtime import target as command_target
    users_app_reads(monkeypatch)
    try:
        rep = Session(Brain(["press #1"] * 6), ClosingTarget(), Reader(), log=lambda *_: None,
                      watch_factory=lambda: None).handle("press ok", "en")
    finally:
        command_target.clear()

    assert rep.stopped and rep.error == "its window was closed" and not rep.finished


def test_a_window_closed_after_an_action_makes_no_further_cloud_planner_call(monkeypatch):
    from runtime import target as command_target
    users_app_reads(monkeypatch)
    brain, executor = CloudBrain(["press #1"] * 6), ClosesAfterActing()
    try:
        rep = Session(brain, executor, Reader(), log=lambda *_: None,
                      watch_factory=lambda: None).handle("press ok", "en")
    finally:
        command_target.clear()

    assert len(brain.calls) == 1 and rep.cloud_calls == 1
    assert executor.ran == ["press #1"] and rep.error == "its window was closed"


def test_a_read_that_finds_the_window_closed_is_never_given_to_the_planner(monkeypatch):
    from runtime import target as command_target
    users_app_reads(monkeypatch, close_on_read=2)
    brain = CloudBrain(["press #1"] * 6)
    try:
        rep = Session(brain, Presses(), Reader(), log=lambda *_: None,
                      watch_factory=lambda: None).handle("press ok", "en")
    finally:
        command_target.clear()

    assert len(brain.calls) == 1
    assert rep.stopped and rep.error == "its window was closed"


@pytest.mark.parametrize("status", ["failed", "stale"])
def test_a_local_done_after_a_final_action_that_did_not_run_is_not_success(monkeypatch, status):
    from runtime.executor import Result

    class DidNotRun(Presses):
        def run(self, action, snap, lang, wait=True):
            self.ran.append(action.line())
            return Result(status, action.line(), "the element is gone")

    read = users_app_reads(monkeypatch)
    brain = Brain(["press #1", "done"])

    rep = Session(brain, DidNotRun(), Reader(), log=lambda *_: None,
                  watch_factory=lambda: None).handle("press ok", "en")

    assert len(brain.calls) == 2 and len(read) == 2
    assert not rep.finished and rep.error == UNVERIFIED


def test_a_local_done_after_a_recovered_action_is_success(monkeypatch):
    from runtime.executor import DONE, FAILED, Result

    class Recovers(Presses):
        def run(self, action, snap, lang, wait=True):
            self.ran.append(action.line())
            status = FAILED if len(self.ran) == 1 else DONE
            return Result(status, action.line())

    users_app_reads(monkeypatch)
    brain = Brain(["press #1", "copy\ndone"])

    rep = Session(brain, Recovers(), Reader(), log=lambda *_: None,
                  watch_factory=lambda: None).handle("copy the text", "en")

    assert len(brain.calls) == 2 and rep.finished and not rep.error


def test_a_local_done_with_no_actions_is_finished(monkeypatch):
    local, brain = session(monkeypatch, ["done"])

    rep = local.handle("do nothing", "en")

    assert rep.finished and not rep.actions and not rep.error and len(brain.calls) == 1


def test_a_report_that_carries_the_screen_it_read_is_still_written(monkeypatch, tmp_path):
    class Unpicklable:
        def __reduce_ex__(self, protocol):
            raise TypeError("Cannot pickle Objective-C objects")

    written = []
    monkeypatch.setattr(S, "append_jsonl", lambda path, record: written.append(record))
    session = Session.__new__(Session)
    report = S.Report(lang="es", transcript="abrí notas", seen=(Unpicklable(), (None, 0)))

    session._write(report)

    assert written and "seen" not in written[0]
    assert report.seen is not None                      # the report itself keeps it for whoever is asked next
