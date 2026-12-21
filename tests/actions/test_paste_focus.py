from __future__ import annotations

from runtime.actions import parse_line
from runtime.executor import DONE, Executor
from runtime.safety import AllowAll

from tests.actions.test_tools import board as board, element, fake_keys as fake_keys, quiet as quiet, reader_for, snap


def test_a_paste_presses_the_shortcut(fake_keys, board, quiet):
    board.text = "hola"
    el = element(1, "Body", focused=True)
    reader = reader_for(el)
    reader.ax.live[el.handle]["AXFocused"] = True
    r = Executor(reader, AllowAll()).run(parse_line("paste"), snap(el), "es")
    assert (r.status, fake_keys.combos) == (DONE, ["cmd+v"])
    assert fake_keys.typed == []                        # a paste is not typing


def test_a_plain_paste_where_the_system_reports_secure_input_is_asked_about_once(fake_keys, board, quiet,
                                                                                 monkeypatch):
    monkeypatch.setattr(Executor, "_secure", staticmethod(lambda: True))
    board.text = "x"

    class Count(AllowAll):
        n = 0

        def ask(self, q, risk, code):
            self.n += 1
            return True

    c = Count()
    el = element(1, "Body", focused=True)
    reader = reader_for(el)
    reader.ax.live[el.handle]["AXFocused"] = True
    r = Executor(reader, c).run(parse_line("paste"), snap(el), "es")
    assert (r.status, r.risk, c.n) == (DONE, "credentials", 1)
    assert fake_keys.combos == ["cmd+v"]
