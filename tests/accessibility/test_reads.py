"""Reading the screen once where it used to be read twice (a read of a heavy page is 0.7 s)."""
import types

from runtime.axtree import Element, Snapshot

from tests.support.live_board import BOARD, BOARD_APP, BoardReader, arm_pre_read
from tests.support.live_fakes import make


class Watch:
    """An app's notifications, scripted: `says` is how many arrive during each read."""

    def __init__(self, heard=0, says=(), pid=BOARD_APP["pid"]):
        self.heard, self.says, self.alive, self.pid = heard, list(says), True, pid

    def mark(self):
        return self.heard

    def changed_since(self, mark):
        return self.heard > mark

    def has_reported(self, mark):
        return self.alive and mark > 0


def page(web=5):
    elements = [Element(id=i + 1, role="AXLink", kind="link", label=f"l{i}", in_web=True) for i in range(web)]
    return Snapshot(app=BOARD_APP.copy(), binding=BOARD, elements=elements)


def reader_of(watch, pages):
    reads = []

    def capture(reader):
        reads.append(1)
        watch.heard += watch.says.pop(0) if watch.says else 0
        return pages.pop(0) if len(pages) > 1 else pages[0]
    return capture, reads


def test_a_page_the_browser_reported_on_and_then_left_alone_is_read_once():
    lc, _, _ = make({})
    watch = Watch(heard=7)                         # it has been reporting since the page was asked for (mark 3)
    capture, reads = reader_of(watch, [page()])

    assert lc._page_quiet(capture, (watch, 3), timeout=2.0) is not None and len(reads) == 1


def test_a_page_still_reporting_changes_is_read_again_until_it_is_quiet():
    lc, _, _ = make({})
    watch = Watch(heard=7, says=[2, 1, 0])         # two reads interrupted by changes, then silence
    capture, reads = reader_of(watch, [page()])

    assert lc._page_quiet(capture, (watch, 3), timeout=2.0) is not None and len(reads) == 3


def test_a_browser_that_has_said_nothing_proves_nothing():
    lc, _, _ = make({})
    watch = Watch(heard=3)                         # nothing since the mark: perhaps it never reports
    capture, reads = reader_of(watch, [page()])

    assert lc._page_quiet(capture, (watch, 3), timeout=2.0) is None and reads == []
    assert lc._page_quiet(capture, None, timeout=2.0) is None


def test_a_page_with_nothing_on_it_yet_is_not_a_page():
    lc, _, _ = make({})
    watch = Watch(heard=7)
    capture, reads = reader_of(watch, [page(web=1), page(web=1), page()])

    assert lc._page_quiet(capture, (watch, 3), timeout=2.0) is not None and len(reads) == 3


class Cloud:
    """Stands in for the session on the planner: remembers what it was handed."""

    def __init__(self):
        self.given = None
        self.brain = object()

    def handle(self, text, lang, t0=None, **given):
        from runtime.session import Report
        self.given = given
        return Report(lang=lang, transcript=text)


def escalate(seen, actions=()):
    from runtime.session import Report
    lc, _, _ = make({})
    if seen is not None:
        snap, (watch, _) = seen
        arm_pre_read(lc, snap, BoardReader(), watch)
    lc.cloud, lc.plans = Cloud(), None
    local = Report(lang="es", transcript="x")
    local.seen, local.actions = seen, list(actions)
    lc._escalate(types.SimpleNamespace(text="x", intent="other", index=0), local, "es", 0.0, [], ())
    return lc.cloud.given


def test_the_planner_is_given_the_screen_the_local_brain_just_read_when_nothing_changed():
    snap, watch = page(), Watch(heard=4)

    assert escalate((snap, (watch, 4)))["first_snap"] is snap


def test_a_screen_that_changed_or_was_acted_on_is_read_again():
    snap = page()

    assert "first_snap" not in escalate((snap, (Watch(heard=5), 4)))                       # the app reported a change
    assert "first_snap" not in escalate((snap, (Watch(heard=4), 4)), [{"line": "press #1", "status": "done"}])
    assert "first_snap" not in escalate(None)                                              # nobody was listening


def test_the_page_that_was_waited_for_has_its_labels_embedded_while_it_is_read_again():
    import threading
    lc, _, session = make({})
    primed, done = [], threading.Event()

    class Brain:
        def prime(self, snap):
            primed.append(snap)
            done.set()

    session.brain = Brain()
    snap = page()
    lc._prime_later(snap)

    assert done.wait(2.0) and primed == [snap]
    lc._prime_later(None)                          # nothing was read: nothing to embed
    assert primed == [snap]
