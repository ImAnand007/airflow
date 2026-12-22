"""Scrolling: the phrases that ask for it, the wheel it turns, and the action that runs it.

Every test here uses a fake: a fake event source for the wheel and a fake Accessibility call
for "scroll this element into view", so no scroll and no window of this Mac is ever touched.
"""
import sys
import types
from collections.abc import Iterator

import pytest

from runtime import apps, fast, keys
from runtime.actions import Action, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, DRY, FAILED, Executor
from runtime.fast import BRAIN, READY, WAIT, Router
from runtime.host import events
from runtime.safety import AllowAll
from runtime.scroll import Scroller, _QuartzEvents


@pytest.fixture(autouse=True)
def fake_apps(monkeypatch):
    """The router asks which apps are installed: answer without reading /Applications."""
    idx = {"safari": "/Applications/Safari.app", "notes": "/System/Applications/Notes.app",
           "notas": "/System/Applications/Notes.app"}
    monkeypatch.setattr(apps, "index", lambda: idx)
    monkeypatch.setattr(apps, "resolve", lambda name, cutoff=0.72, prefix=True: None)


def steps(text, code, **kw):
    return [(s.intent, s.status, s.line) for s in Router().parse(text, code, **kw)]


def scroll_lines(text, code, **kw):
    return [s.line for s in Router().parse(text, code, **kw) if s.intent == "scroll"]


# --------------------------------------------------------------------- the spoken words
def test_every_direction_has_plenty_of_ways_to_say_it():
    phrases = fast.scroll_phrases()
    for code in ("es", "en"):
        for direction in ("down", "up", "top", "bottom"):
            assert len(phrases[code][direction]) >= 8, (code, direction)


def test_no_phrase_means_two_directions():
    for code, by_direction in fast.scroll_phrases().items():
        owner: dict[str, str] = {}
        for direction, phrases in by_direction.items():
            for phrase in phrases:
                assert owner.setdefault(str(phrase).lower(), direction) == direction, (code, phrase)
    assert Router().pack("es").scroll and Router().pack("en").scroll


@pytest.mark.parametrize("code", ["es", "en"])
def test_every_phrase_becomes_its_line(code):
    router = Router()
    for direction, phrases in fast.scroll_phrases()[code].items():
        for phrase in phrases:
            got = [s.line for s in router.parse(phrase, code, final=True)]
            assert got == [f"scroll {direction}"], (phrase, got)


def test_a_word_that_a_longer_phrase_can_extend_waits_for_a_close():
    assert steps("bajá", "es", final=True) == [("scroll", READY, "scroll down")]
    assert steps("bajá un poco", "es") == [("scroll", WAIT, None)]    # "... el volumen"
    assert steps("bajá un poco", "es", quiet_ms=240) == steps("scrolleá para abajo", "es")
    assert steps("down", "en") == [("scroll", WAIT, None)]
    assert steps("down", "en", quiet_ms=200) == [("scroll", WAIT, None)]   # silence alone closes nothing
    assert steps("más", "es", final=True) == [("scroll", BRAIN, None)]     # only the start of a phrase


def test_scrolling_after_opening_a_site():
    assert steps("Abrí Mercado Libre. Bajá.", "es", final=True) == [
        ("open", READY, 'open_url "https://www.mercadolibre.com.ar"'), ("scroll", READY, "scroll down")]
    assert steps("Abrí Mercado Libre. Más abajo.", "es", final=True)[1] == ("scroll", READY, "scroll down")
    assert steps("Abrí Mercado Libre. Andá abajo de todo.", "es", final=True)[1] == (
        "scroll", READY, "scroll bottom")
    assert steps("Open YouTube and scroll down", "en", final=True) == [
        ("open", READY, 'open_url "https://www.youtube.com"'), ("scroll", READY, "scroll down")]
    assert steps("open notes and go to the top", "en", final=True)[1] == ("scroll", READY, "scroll top")


def test_a_scroll_does_not_change_what_is_in_front():
    # the search still has nowhere to stay, so it can go to the web, as if the scroll were not said
    assert steps("Bajá. Buscame una licuadora.", "es", final=True) == [
        ("scroll", READY, "scroll down"),
        ("search", READY, 'open_url "https://www.google.com/search?q=licuadora"')]


def test_words_that_are_not_a_scroll_command_stay_with_the_brain():
    assert scroll_lines("bajá el volumen", "es", final=True) == []
    assert steps("bajá el volumen", "es", final=True) == [("recipe", READY, None)]      # the volume keys, by rule: not a scroll
    assert scroll_lines("andá abajo de la cama", "es", final=True) == []
    assert scroll_lines("cerrá la ventana", "es", final=True) == []


# --------------------------------------------------------------------- the wheel
class FakeEvents:
    """Records what would have been posted, and how tall the screen is."""

    def __init__(self, height=1000.0):
        self.height = height
        self.wheels: list[float] = []

    def wheel(self, dy: float) -> None:
        self.wheels.append(dy)

    def screen_height(self) -> float:
        return self.height


def test_a_page_down_is_less_than_a_screen_in_small_steps():
    ev = FakeEvents(height=1000.0)
    Scroller(ev).page("down")
    assert sum(ev.wheels) == -450.0                       # up is positive, so down is negative
    assert len(ev.wheels) > 1
    assert all(abs(dy) <= 400 for dy in ev.wheels)        # no single delta an app would clamp


def test_up_and_the_edges():
    ev = FakeEvents(height=900.0)
    s = Scroller(ev)
    s.page("up", fraction=0.5)
    assert sum(ev.wheels) == 450.0
    ev.wheels.clear()
    s.edge("bottom")
    assert sum(ev.wheels) < -9000                        # far more than a page
    ev.wheels.clear()
    s.edge("top")
    assert sum(ev.wheels) > 9000


@pytest.mark.parametrize("call", [("page", "top"), ("page", "bottom"), ("edge", "up"), ("edge", "down")])
def test_page_and_edge_refuse_the_other_words(call):
    method, direction = call
    with pytest.raises(ValueError):
        getattr(Scroller(FakeEvents()), method)(direction)


def test_importing_and_building_touch_no_quartz():
    import runtime.scroll as scroll_module
    assert not hasattr(scroll_module, "Quartz")
    assert Scroller()._events is None


class FakeQuartz(types.ModuleType):
    CGEventSetFlags = staticmethod(lambda event, flags: None)

    def __init__(self):
        super().__init__("Quartz")
        self.posted = []
        self.kCGEventSourceUserData = 45
        self.kCGScrollEventUnitPixel = 0
        self.CGEventSetFlags = lambda ev, flags: setattr(ev, "flags", flags)

    def CGEventCreateScrollWheelEvent(self, src, unit, n, dy):
        return types.SimpleNamespace(fields={}, dy=dy)

    def CGMainDisplayID(self):
        return 1

    def CGDisplayBounds(self, display):
        return types.SimpleNamespace(size=types.SimpleNamespace(height=1000.0))

    def CGEventSetIntegerValueField(self, ev, field, value):
        ev.fields[field] = value

    def CGEventGetIntegerValueField(self, ev, field):
        return ev.fields.get(field, 0)

    def CGEventPost(self, tap, ev):
        self.posted.append(ev)


@pytest.fixture
def quartz(monkeypatch, keyboard_guard) -> Iterator[FakeQuartz]:
    fake = FakeQuartz()
    monkeypatch.setitem(sys.modules, "Quartz", fake)
    events.use_keyboard(fake)
    try:
        yield fake
    finally:
        events.use_keyboard(keyboard_guard)


def test_the_wheel_events_are_tagged_as_ours(quartz):
    """Untagged, the agent's own scroll would read as the user and stop the agent."""
    assert Scroller(_QuartzEvents()).page("down") is True
    assert quartz.posted
    assert all(ev.fields[quartz.kCGEventSourceUserData] == keys.MAGIC for ev in quartz.posted)
    assert all(keys.is_ours(ev) for ev in quartz.posted)


class StopAfter:
    """A stop flag that turns True on the (n+1)-th question, and counts the questions."""

    def __init__(self, n):
        self.n, self.asked = n, 0

    def __call__(self):
        self.asked += 1
        return self.asked > self.n


def test_a_stop_stops_the_wheel_where_it_is():
    ev = FakeEvents(height=1000.0)
    stop = StopAfter(2)
    assert Scroller(ev).edge("bottom", should_stop=stop) is False
    assert len(ev.wheels) == 2                       # the rest of the 60 steps never went out
    assert stop.asked == 3                           # asked before each step, and once more
    assert sum(ev.wheels) > -1000                    # nowhere near the bottom


def test_a_page_that_finishes_says_so():
    ev = FakeEvents(height=1000.0)
    assert Scroller(ev).page("down", should_stop=lambda: False) is True
    assert sum(ev.wheels) == -450.0


def test_a_stop_before_the_wheel_moves_nothing():
    ev = FakeEvents(height=1000.0)
    assert Scroller(ev).page("up", should_stop=lambda: True) is False
    assert ev.wheels == []


class FakeAS:
    def __init__(self, err=0):
        self.err = err
        self.asks: list[tuple] = []

    def AXUIElementPerformAction(self, handle, action):
        self.asks.append((handle, action))
        return self.err


def test_reveal_asks_the_element_to_scroll_itself_into_view():
    as_ = FakeAS(0)
    assert Scroller(FakeEvents()).reveal(types.SimpleNamespace(AS=as_), "element") is True
    assert as_.asks == [("element", "AXScrollToVisible")]
    as_ = FakeAS((0, None))                              # pyobjc reports some calls as a tuple
    assert Scroller(FakeEvents()).reveal(types.SimpleNamespace(AS=as_), "element") is True
    as_ = FakeAS(-25201)
    assert Scroller(FakeEvents()).reveal(types.SimpleNamespace(AS=as_), "element") is False


def test_a_stopped_reveal_never_asks_the_app():
    as_ = FakeAS(0)
    ax = types.SimpleNamespace(AS=as_)
    assert Scroller(FakeEvents()).reveal(ax, "element", should_stop=lambda: True) is False
    assert as_.asks == []


# --------------------------------------------------------------------- the executor
class FakeScroller:
    def __init__(self, revealed=True):
        self.revealed = revealed
        self.calls: list[tuple] = []

    def page(self, direction, fraction=0.45, should_stop=None):
        self.calls.append(("page", direction))

    def edge(self, direction, should_stop=None):
        self.calls.append(("edge", direction))

    def reveal(self, ax, handle, should_stop=None):
        self.calls.append(("reveal", handle))
        return self.revealed


class FakeReader:
    def __init__(self, err=0):
        self.as_ = FakeAS(err)
        self.ax = types.SimpleNamespace(AS=self.as_)


def snapshot(handle="element"):
    el = Element(id=1, role="AXLink", kind="link", label="Más resultados", handle=handle)
    return Snapshot(app={"name": "Safari"}, elements=[el])


@pytest.mark.parametrize("direction,call", [("down", ("page", "down")), ("up", ("page", "up")),
                                            ("top", ("edge", "top")), ("bottom", ("edge", "bottom"))])
def test_the_executor_turns_the_wheel(direction, call):
    ex = Executor(FakeReader())
    assert ex.scroller is None                           # nothing is made until it is needed
    sc = FakeScroller()
    ex.scroller = sc
    r = ex.run(Action("scroll", text=direction), None, "es")
    assert (r.status, r.action) == (DONE, f"scroll {direction}")
    assert sc.calls == [call]
    assert ex.scroller is sc


def test_the_executor_brings_an_element_into_view():
    ex = Executor(FakeReader())
    ex.scroller = Scroller(FakeEvents())              # the real one: only the screen call is fake
    r = ex.run(Action("scroll", target=1), snapshot(), "es")
    assert r.status == DONE
    assert ex.reader.as_.asks == [("element", "AXScrollToVisible")]


def test_an_element_that_cannot_be_revealed_fails_with_a_reason():
    ex = Executor(FakeReader())
    ex.scroller = FakeScroller(revealed=False)
    r = ex.run(Action("scroll", target=1), snapshot(), "es")
    assert r.status == FAILED and r.detail
    ex = Executor(FakeReader())
    ex.scroller = FakeScroller()
    r = ex.run(Action("scroll", target=1), snapshot(handle=None), "es")
    assert r.status == FAILED and "live element" in r.detail
    assert ex.scroller.calls == []


def test_a_dry_run_scrolls_nothing():
    ex = Executor(FakeReader(), dry_run=True)
    sc = ex.scroller = FakeScroller()
    assert ex.run(Action("scroll", text="down"), None, "es").status == DRY
    assert ex.run(Action("scroll", target=1), snapshot(), "es").status == DRY
    assert sc.calls == []

# --------------------------------------------------------------------- out of view
class RevealAX:
    """An accessibility layer where a revealed element reports its new place."""
    def __init__(self):
        self.AS = types.SimpleNamespace(AXUIElementPerformAction=lambda handle, action: (self.pressed.append((handle, action)), 0)[1])
        self.pressed = []

    def attrs(self, handle, names):
        if "AXFrame" in names:
            return {"AXFrame": [300.0, 400.0, 100.0, 20.0]}
        return {"AXRole": "AXLink", "AXTitle": "Mi canal"}


def out_of_view_press(monkeypatch, el, window):
    from runtime import executor
    glides = []
    hands = types.SimpleNamespace(glide_to=lambda x, y, ms=180, should_stop=None: glides.append((x, y)) or True)
    monkeypatch.setattr(executor.time, "sleep", lambda s: None)
    ax, sc = RevealAX(), FakeScroller()
    ex = Executor(types.SimpleNamespace(ax=ax), AllowAll(), input_device=hands)
    ex.scroller = sc
    ex._window_frame = lambda snap: window
    snap = Snapshot(app={"pid": 1, "bundle_id": "com.apple.Safari"}, elements=[el])
    r = ex.run(parse_line("press #1"), snap, "es")
    return r, sc, glides, ax


def test_an_element_below_the_fold_is_brought_into_view_and_the_pointer_goes_where_it_now_is(monkeypatch):
    el = Element(id=1, role="AXLink", kind="link", label="Mi canal", frame=[300.0, 2400.0, 100.0, 20.0], handle="h", in_web=True)
    r, sc, glides, ax = out_of_view_press(monkeypatch, el, [0.0, 0.0, 1400.0, 900.0])
    assert r.status == DONE and sc.calls == [("reveal", "h")]
    assert glides == [(350.0, 410.0)] and ("h", "AXPress") in ax.pressed


def test_an_element_in_view_is_not_scrolled(monkeypatch):
    el = Element(id=1, role="AXLink", kind="link", label="Mi canal", frame=[300.0, 400.0, 100.0, 20.0], handle="h", in_web=True)
    r, sc, glides, ax = out_of_view_press(monkeypatch, el, [0.0, 0.0, 1400.0, 900.0])
    assert r.status == DONE and sc.calls == [] and glides == [(350.0, 410.0)]


def test_an_element_the_reader_marked_out_of_view_is_revealed_in_any_app(monkeypatch):
    el = Element(id=1, role="AXLink", kind="link", label="Mi canal", frame=[300.0, 400.0, 100.0, 20.0], handle="h", offscreen=True)
    r, sc, glides, ax = out_of_view_press(monkeypatch, el, None)
    assert r.status == DONE and sc.calls == [("reveal", "h")] and el.offscreen is False


# --------------------------------------------------------------------- reading below the fold
def test_inside_a_page_the_walk_keeps_reading_what_is_out_of_view():
    from runtime.axtree import _visit_below_fold
    window = {"clip": [0, 0, 1000, 800], "in_web": True}
    footer = {"role": "AXGroup"}
    descend, child = _visit_below_fold(footer, {"AXFrame": [0, 2000, 1000, 200]}, 3, window)
    assert footer.get("offscreen") and descend and child.get("below")
    link = {"role": "AXLink", "title": "Privacy Policy"}
    descend, _ = _visit_below_fold(link, {"AXFrame": [10, 2050, 120, 20]}, 4, child)
    assert link.get("offscreen") and not descend          # it carries its own name: nothing to read under it


def test_outside_pages_what_is_out_of_view_is_still_not_read():
    from runtime.axtree import _visit_below_fold
    row = {"role": "AXGroup"}
    descend, _ = _visit_below_fold(row, {"AXFrame": [0, 2000, 1000, 200]}, 3, {"clip": [0, 0, 1000, 800], "in_web": False})
    assert row.get("offscreen") and not descend
