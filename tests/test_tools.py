"""The verbs that carry a task across apps: copy, paste, select, history, tabs, focus, read.

Every test uses fakes: the keys pressed, the clipboard, the Accessibility reads and the Carbon
secure-input check are replaced, so nothing here touches this Mac's keyboard, pasteboard or
windows.
"""
import types

import pytest

from runtime import clipboard, keys
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, DRY, FAILED, NOOP, REFUSED, STALE, STOPPED, Executor
from runtime.safety import AllowAll, DenyAll


# --------------------------------------------------------------------- the clipboard
class FakePasteboard:
    """The two AppKit calls runtime.clipboard makes, and nothing else."""

    def __init__(self, text="", accepts=True, boom=False):
        self.text, self.accepts, self.boom = text, accepts, boom
        self.cleared = 0

    def stringForType_(self, kind):
        assert kind == clipboard.TEXT_TYPE
        if self.boom:
            raise RuntimeError("no pasteboard")          # what AppKit raises without a session
        return self.text

    def clearContents(self):
        self.cleared += 1
        self.text = ""

    def setString_forType_(self, text, kind):
        assert kind == clipboard.TEXT_TYPE
        if self.boom or not self.accepts:
            return False
        self.text = text
        return True


def test_the_clipboard_reads_and_writes_text():
    board = FakePasteboard("antes")
    assert clipboard.get(board) == "antes"
    assert clipboard.set("hola che", board) is True
    assert clipboard.get(board) == "hola che"
    assert board.cleared == 1


def test_the_clipboard_never_raises():
    assert clipboard.get(FakePasteboard(boom=True)) == ""
    assert clipboard.set("x", FakePasteboard(boom=True)) is False
    assert clipboard.set("x", FakePasteboard(accepts=False)) is False
    assert clipboard.get(FakePasteboard(None)) == ""
    assert clipboard.get(FakePasteboard(0)) == ""        # a number is not text


def test_importing_the_clipboard_does_not_load_appkit():
    import runtime.clipboard as module
    assert not hasattr(module, "AppKit")                 # the framework is imported inside the calls


# --------------------------------------------------------------------- the executor
class FakeAX:
    """The slice of the Accessibility layer these verbs read and set."""

    def __init__(self, live=None, focus=True):
        self.live, self.focus = live or {}, focus
        self.focused: list = []
        self.AS = types.SimpleNamespace(AXUIElementPerformAction=lambda handle, action: 0)

    def attrs(self, handle, names):
        return dict(self.live.get(handle, {}))

    def set_attr(self, handle, name, value):
        self.focused.append((handle, name, value))
        return 0 if self.focus else -25201


class FakeReader:
    def __init__(self, live=None, focus=True):
        self.ax = FakeAX(live, focus)


def element(i, label, handle="h1", frame=(), **kw):
    return Element(id=i, role=kw.pop("role", "AXTextField"), kind=kw.pop("kind", "textfield"),
                   label=label, frame=list(frame) if frame else None, handle=handle, **kw)


def reader_for(*elements, focus=True):
    """A reader whose live reads still say what the snapshot saw (nothing is stale)."""
    live = {e.handle: {"AXRole": e.role, "AXTitle": e.label} for e in elements if e.handle}
    return FakeReader(live, focus)


def snap(*elements, bundle="com.apple.Notes"):
    return Snapshot(app={"name": "App", "bundle_id": bundle, "pid": 1}, elements=list(elements))


class Pressed:
    """Records the keys, clicks and typing the executor asks for."""

    def __init__(self):
        self.combos, self.clicks, self.typed = [], [], []

    def press(self, combo):
        self.combos.append(combo)

    def click(self, x, y, count=1):
        self.clicks.append((x, y))

    def type_text(self, text, **kw):
        self.typed.append(text)
        return True


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    """The Carbon check, the focus pause and the clipboard poll never reach the system."""
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: False))
    monkeypatch.setattr("runtime.executor.time.sleep", lambda s: None)


@pytest.fixture
def fake_keys(monkeypatch):
    p = Pressed()
    monkeypatch.setattr(keys, "press", p.press)
    monkeypatch.setattr(keys, "click", p.click)
    monkeypatch.setattr(keys, "type_text", p.type_text)
    monkeypatch.setattr(keys, "glide_to", lambda *a, **k: True)
    return p


class FakeClipboard:
    """The clipboard the executor reads and writes; `answers` fakes an app that copies late."""

    def __init__(self, text="", answers=None):
        self.text, self.answers, self.sets = text, list(answers or []), []

    def get(self):
        if self.answers:
            self.text = self.answers.pop(0)
        return self.text

    def set(self, text):
        self.sets.append(text)
        self.text = text
        return True


@pytest.fixture
def board(monkeypatch):
    b = FakeClipboard()
    monkeypatch.setattr(clipboard, "get", b.get)
    monkeypatch.setattr(clipboard, "set", b.set)
    return b


# --------------------------------------------------------------------- copy
def test_a_plain_copy_presses_the_shortcut_and_reports_what_is_now_copied(fake_keys, board):
    board.text, board.answers = "antes", ["antes", "lo que quedó copiado"]
    r = Executor(FakeReader(), AllowAll()).run(parse_line("copy"), None, "es")
    assert (r.status, r.detail) == (DONE, "lo que quedó copiado")
    assert fake_keys.combos == ["cmd+c"]


def test_a_copy_that_changes_nothing_says_nothing_was_selected(fake_keys, board, monkeypatch):
    monkeypatch.setattr("runtime.executor.CLIPBOARD_WAIT_S", 0.0)
    board.text = "antes"
    r = Executor(FakeReader(), AllowAll()).run(parse_line("copy"), None, "es")
    assert r.status == FAILED and "nothing was selected" in r.detail
    assert fake_keys.combos == ["cmd+c"]


def test_the_copy_detail_is_the_first_200_characters(fake_keys, board):
    board.text, board.answers = "", ["", "x" * 500]
    r = Executor(FakeReader(), AllowAll()).run(parse_line("copy"), None, "es")
    assert r.status == DONE and r.detail == "x" * 200


def test_a_stop_while_the_copy_is_being_answered_stops_it(fake_keys, board, monkeypatch):
    monkeypatch.setattr("runtime.executor.CLIPBOARD_WAIT_S", 0.0)
    board.text = "antes"
    ex = Executor(FakeReader(), AllowAll())

    def press(combo):                                  # the user takes the Mac back as it copies
        fake_keys.combos.append(combo)
        ex.stop.set()

    monkeypatch.setattr(keys, "press", press)
    assert ex.run(parse_line("copy"), None, "es").status == STOPPED


def test_copying_an_element_puts_its_label_on_the_clipboard_without_touching_the_screen(fake_keys, board):
    el = element(1, "la primera nota")
    r = Executor(reader_for(el), AllowAll()).run(parse_line("copy #1"), snap(el), "es")
    assert (r.status, r.detail) == (DONE, "la primera nota")
    assert board.sets == ["la primera nota"]
    assert fake_keys.combos == [] and fake_keys.clicks == []


def test_copying_a_quoted_text_puts_it_on_the_clipboard(fake_keys, board):
    r = Executor(FakeReader(), AllowAll()).run(parse_line('copy "hola che"'), None, "es")
    assert (r.status, r.detail, board.sets) == (DONE, "hola che", ["hola che"])
    assert fake_keys.combos == []


def test_an_element_without_a_label_has_nothing_to_copy(fake_keys, board):
    el = element(1, "   ")
    r = Executor(reader_for(el), AllowAll()).run(parse_line("copy #1"), snap(el), "es")
    assert r.status == FAILED and board.sets == []


def test_a_clipboard_that_cannot_be_written_fails(fake_keys, monkeypatch):
    monkeypatch.setattr(clipboard, "set", lambda text: False)
    r = Executor(FakeReader(), AllowAll()).run(parse_line('copy "x"'), None, "es")
    assert r.status == FAILED and "clipboard" in r.detail


# --------------------------------------------------------------------- paste
def test_pasting_an_empty_clipboard_fails_before_touching_the_keys(fake_keys, board):
    board.text = ""
    r = Executor(FakeReader(), AllowAll()).run(parse_line("paste"), snap(), "es")
    assert r.status == FAILED and "empty" in r.detail
    assert fake_keys.combos == []


def test_a_paste_presses_the_shortcut(fake_keys, board):
    board.text = "hola"
    r = Executor(FakeReader(), AllowAll()).run(parse_line("paste"), None, "es")
    assert (r.status, fake_keys.combos) == (DONE, ["cmd+v"])
    assert fake_keys.typed == []                        # a paste is not typing


def test_a_paste_into_an_element_focuses_it_first(fake_keys, board):
    board.text = "hola"
    el = element(1, "documento")
    reader = reader_for(el)
    r = Executor(reader, AllowAll()).run(parse_line("paste #1"), snap(el), "es")
    assert r.status == DONE
    assert reader.ax.focused == [("h1", "AXFocused", True)]
    assert fake_keys.combos == ["cmd+v"]


def test_a_paste_can_focus_by_clicking_when_accessibility_cannot(fake_keys, board):
    board.text = "hola"
    el = element(1, "documento", frame=(100.0, 100.0, 40.0, 20.0))
    r = Executor(reader_for(el, focus=False), AllowAll()).run(parse_line("paste #1"), snap(el), "es")
    assert (r.status, r.fallback) == (DONE, "pixel")
    assert fake_keys.clicks == [(120.0, 110.0)] and fake_keys.combos == ["cmd+v"]


def test_a_paste_into_a_changed_element_is_stale(fake_keys, board):
    board.text = "hola"
    el = element(1, "documento")
    r = Executor(FakeReader({"h1": {"AXRole": "AXTextField", "AXTitle": "otro"}}), AllowAll()) \
        .run(parse_line("paste #1"), snap(el), "es")
    assert r.status == STALE and fake_keys.combos == []


def test_a_paste_into_a_disabled_element_fails(fake_keys, board):
    board.text = "hola"
    el = element(1, "documento", enabled=False)
    r = Executor(reader_for(el), AllowAll()).run(parse_line("paste #1"), snap(el), "es")
    assert r.status == FAILED and "disabled" in r.detail
    assert fake_keys.combos == []


def test_a_paste_in_a_terminal_needs_confirmation(fake_keys, board):
    board.text = "rm -rf ~"
    term = snap(element(1, "zsh", role="AXTextArea", kind="textarea"), bundle="com.apple.Terminal")
    r = Executor(FakeReader(), DenyAll()).run(parse_line("paste"), term, "es")
    assert (r.status, r.risk) == (REFUSED, "terminal")
    assert fake_keys.combos == []


def test_a_paste_into_a_password_field_needs_confirmation(fake_keys, board):
    board.text = "hunter2"
    el = element(1, "Contraseña", secure=True)
    r = Executor(reader_for(el), DenyAll()).run(parse_line("paste #1"), snap(el), "es")
    assert (r.status, r.risk) == (REFUSED, "credentials")
    assert fake_keys.combos == []
    assert Executor(reader_for(el), AllowAll()).run(parse_line("paste #1"), snap(el), "es").status == DONE


def test_a_plain_paste_where_the_system_reports_secure_input_is_asked_about_once(fake_keys, board, monkeypatch):
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: True))
    board.text = "x"

    class Count(AllowAll):
        n = 0

        def ask(self, q, risk, code):
            self.n += 1
            return True

    c = Count()
    r = Executor(FakeReader(), c).run(parse_line("paste"), snap(), "es")
    assert (r.status, r.risk, c.n) == (DONE, "credentials", 1)
    assert fake_keys.combos == ["cmd+v"]


# --------------------------------------------------------------------- focus, shortcuts, read
def test_a_focus_gives_the_keyboard_away_without_typing(fake_keys):
    el = element(1, "documento")
    reader = reader_for(el)
    r = Executor(reader, AllowAll()).run(parse_line("focus #1"), snap(el), "es")
    assert r.status == DONE
    assert reader.ax.focused == [("h1", "AXFocused", True)]
    assert fake_keys.combos == [] and fake_keys.typed == []


def test_focusing_a_password_field_cannot_be_asked_and_is_not_a_keystroke(fake_keys, monkeypatch):
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: True))
    el = element(1, "Contraseña", secure=True)

    class Count(DenyAll):
        n = 0

        def ask(self, q, risk, code):
            self.n += 1
            return False

    c = Count()
    r = Executor(reader_for(el), c).run(parse_line("focus #1"), snap(el), "es")
    assert (r.status, c.n) == (DONE, 0)


@pytest.mark.parametrize("line,combo", [
    ("select all", "cmd+a"), ("back", "cmd+["), ("forward", "cmd+]"), ("tab new", "cmd+t"),
    ("tab close", "cmd+w"), ("tab next", "ctrl+tab"), ("tab previous", "ctrl+shift+tab")])
def test_the_shortcut_verbs_press_their_combo(line, combo, fake_keys):
    r = Executor(FakeReader(), AllowAll()).run(parse_line(line), snap(), "es")
    assert (r.status, fake_keys.combos) == (DONE, [combo])


def test_closing_a_tab_in_a_terminal_needs_confirmation(fake_keys):
    term = snap(bundle="com.apple.Terminal")
    r = Executor(FakeReader(), DenyAll()).run(parse_line("tab close"), term, "es")
    assert (r.status, r.risk) == (REFUSED, "terminal")
    assert fake_keys.combos == []


def test_the_other_tab_keys_in_a_terminal_are_harmless(fake_keys):
    term = snap(bundle="com.apple.Terminal")
    r = Executor(FakeReader(), DenyAll()).run(parse_line("tab next"), term, "es")
    assert (r.status, fake_keys.combos) == (DONE, ["ctrl+tab"])


def test_read_and_answer_do_nothing_but_carry_their_words(fake_keys):
    ex = Executor(FakeReader(), AllowAll())
    read = ex.run(parse_line("read"), snap(), "es")
    answer = ex.run(parse_line('answer "la nota dice hola"'), snap(), "es")
    assert (read.status, read.detail) == (NOOP, "")
    assert (answer.status, answer.detail) == (NOOP, "la nota dice hola")
    assert fake_keys.combos == [] and fake_keys.typed == []


# --------------------------------------------------------------------- dry run and stop
@pytest.mark.parametrize("line", ["copy", 'copy "x"', "paste", "select all", "back", "forward",
                                  "tab new", "focus #1"])
def test_a_dry_run_touches_nothing(line, fake_keys, board):
    board.text = "antes"
    el = element(1, "nota")
    ex = Executor(reader_for(el), AllowAll(), dry_run=True)
    r = ex.run(parse_line(line), snap(el), "es")
    assert r.status == DRY
    assert fake_keys.combos == [] and fake_keys.typed == [] and board.sets == []


@pytest.mark.parametrize("line", ["copy", 'copy "x"', "paste", "paste #1", "select all", "back",
                                  "forward", "tab close", "focus #1"])
def test_the_stop_flag_wins_before_anything_happens(line, fake_keys, board):
    board.text = "hola"
    el = element(1, "nota")
    ex = Executor(reader_for(el), AllowAll())
    ex.stop.set()
    r = ex.run(parse_line(line), snap(el), "es")
    assert r.status == STOPPED
    assert fake_keys.combos == [] and board.sets == []
