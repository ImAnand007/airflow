"""A second read of a window its app said nothing about since the first costs no call. Fakes only."""
import pytest

import tests.support.axfakes as F
from runtime import axtree, reuse, screencache
from runtime import target as command_target


class Observer:
    """An app's notifications, sent by the test with `hear`."""

    def __init__(self, pid, starts=True, heard=1):
        self.pid, self.starts, self.heard, self.last_at = pid, starts, heard, 0.0

    def start(self):
        return self.starts

    def stop(self):
        pass

    def hear(self):
        self.heard += 1


class Observers:
    def __init__(self, starts=True, heard=1):
        self.starts, self.heard, self.made = starts, heard, []

    def __call__(self, pid):
        self.made.append(Observer(pid, self.starts, self.heard))
        return self.made[-1]


@pytest.fixture(autouse=True)
def a_quiet_start():
    axtree.forget_context_menu()
    axtree.forget_menus()
    command_target.clear()
    yield
    axtree.forget_context_menu()
    command_target.clear()


def setup(nodes=None, starts=True, during=None, heard=1):
    observers = Observers(starts, heard)
    reads = screencache.ScreenCache(make_observer=observers)
    ax = F.CountingAX(nodes or F.heavy_page(), during=during)
    return F.FakeReader(ax), ax, reads, observers


def test_a_second_read_with_nothing_heard_costs_no_call():
    reader, ax, reads, _ = setup()
    first = reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    second = reuse.capture(reader, reads, menus=False)

    assert ax.calls == calls and second.stats.get(reuse.REUSED)
    assert [element.line() for element in second.elements] == [element.line() for element in first.elements]


def test_a_notification_after_the_read_means_reading_again():
    reader, ax, reads, observers = setup()
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    observers.made[0].hear()
    second = reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls and not second.stats.get(reuse.REUSED)


def test_a_notification_while_the_window_was_read_means_it_is_never_given_again():
    observers = []

    def hear_once_inside_the_page(element):
        if element == "link 300" and observers[0].made and observers[0].made[0].heard == 1:
            observers[0].made[0].hear()

    reader, ax, reads, made = setup(during=hear_once_inside_the_page)
    observers.append(made)
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls


def test_an_action_of_che_means_reading_again():
    reader, ax, reads, _ = setup()
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    axtree.forget_menus()
    reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls


def test_a_watch_that_cannot_hear_never_gives_a_read_again():
    reader, ax, reads, _ = setup(starts=False)
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls


def test_an_app_that_has_never_said_anything_is_read_every_time():
    reader, ax, reads, _ = setup(heard=0)
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls


def test_reuse_turned_off_reads_every_time(monkeypatch):
    monkeypatch.setattr(reuse, "is_enabled", lambda: False)
    reader, ax, reads, _ = setup()
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls


def test_an_open_context_menu_is_read_every_time():
    reader, ax, reads, _ = setup(F.with_context_menu(F.heavy_page()))
    axtree.note_context_menu(F.MENU_OWNER)
    first = reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    reuse.capture(reader, reads, menus=False)

    assert first.scope == "context menu" and ax.calls == 2 * calls


def test_a_read_of_a_whole_page_is_never_given_again():
    reader, ax, reads, _ = setup()
    with axtree.whole_page():
        reuse.capture(reader, reads, menus=False)
        calls = ax.calls
        reuse.capture(reader, reads, menus=False)

    assert ax.calls == 2 * calls


def test_another_pinned_window_means_reading_again(monkeypatch):
    monkeypatch.setattr(command_target, "is_enabled", lambda: True)
    nodes = F.heavy_page()
    reader, ax, reads, _ = setup(nodes)
    command_target.pin(reader)
    reuse.capture(reader, reads, menus=False)

    nodes["app"]["AXFocusedWindow"] = "another window"
    command_target.pin(reader)
    second = reuse.capture(reader, reads, menus=False)

    assert not second.stats.get(reuse.REUSED) and second.elements == []


def test_a_read_given_again_belongs_to_the_caller():
    reader, ax, reads, _ = setup()
    first = reuse.capture(reader, reads, menus=False)
    first.elements[0].label = "changed by the first holder"
    first.add([axtree.Element(id=999, role="AXButton", kind="button", label="seen", seen=True)])

    second = reuse.capture(reader, reads, menus=False)

    assert second.elements[0].label == "close" and second.get(999) is None


def test_the_menus_are_added_after_the_window_of_a_read_given_again():
    reader, ax, reads, _ = setup(F.with_menu_bar(F.heavy_page()))
    window = reuse.capture(reader, reads, menus=False)

    whole = reuse.capture(reader, reads, menus=True)

    assert whole.stats.get(reuse.REUSED)
    assert whole.elements[-1].line() == f'#{len(window.elements) + 1} menu "File > New Window" cmd+n'
    assert whole.get(len(window.elements) + 1).kind == "menu"


def test_a_sheet_read_alone_is_given_again_alone():
    reader, ax, reads, _ = setup(F.with_sheet(F.heavy_page()))
    reuse.capture(reader, reads, menus=False)
    calls = ax.calls

    second = reuse.capture(reader, reads, menus=False)

    assert ax.calls == calls and second.scope == "sheet" and len(second.elements) == 12


def test_a_notification_while_a_read_was_made_makes_the_stored_read_stale():
    observers = Observers()
    reads = screencache.ScreenCache(make_observer=observers)
    mark = reads.watch(1).mark()

    observers.made[0].hear()
    reads.store(1, axtree.Snapshot(app={"pid": 1}), mark)

    assert reads.fresh(1) is None


def test_a_kept_read_is_as_old_as_the_moment_its_read_began():
    import time

    class Recording(screencache.ScreenCache):
        read_at = None

        def store(self, pid, snapshot, mark=None, read_at=None):
            self.read_at = read_at
            super().store(pid, snapshot, mark)

    while_reading: list[float] = []
    ax = F.CountingAX(F.heavy_page(), during=lambda element: while_reading.append(time.monotonic()))
    reads = Recording(make_observer=Observers())

    reuse.capture(F.FakeReader(ax), reads, menus=False)

    assert reads.read_at is not None and reads.read_at <= min(while_reading)


def test_a_second_look_at_an_unchanged_screen_for_a_rule_line_costs_no_call():
    from tests.commands.test_live import make
    reader, ax, reads, _ = setup()
    lc, _, session = make({})
    session.reader, session.watches = reader, reads
    session._listen = lambda snap, front=False: (reads.watch(F.APP["pid"]), reads.watch(F.APP["pid"]).mark())
    lc._screen()
    calls = ax.calls

    lc._screen()

    assert ax.calls == calls
