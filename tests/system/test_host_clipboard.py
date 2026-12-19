from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from runtime import clipboard, host
from runtime.host.clipboard import MacClipboard

ROOT = Path(__file__).resolve().parent.parent.parent


class FakePasteboard:
    def __init__(self, text: Any = "", accepts: bool = True, boom: bool = False) -> None:
        self.text = text
        self.accepts = accepts
        self.boom = boom
        self.cleared = 0

    def stringForType_(self, kind: str) -> Any:
        assert kind == clipboard.TEXT_TYPE
        if self.boom:
            raise RuntimeError("no pasteboard")

        return self.text

    def clearContents(self) -> None:
        self.cleared += 1
        self.text = ""

    def setString_forType_(self, text: str, kind: str) -> bool:
        assert kind == clipboard.TEXT_TYPE
        if self.boom:
            raise RuntimeError("no pasteboard")

        if not self.accepts:
            return False

        self.text = text
        return True


class FakeClipboard:
    def __init__(self, text: str | None = None, accepts: bool = True, boom: bool = False) -> None:
        self.text = text
        self.accepts = accepts
        self.boom = boom
        self.written: list[str] = []

    def get(self) -> str | None:
        if self.boom:
            raise RuntimeError("no clipboard")

        return self.text

    def set(self, text: str) -> bool:
        if self.boom:
            raise RuntimeError("no clipboard")

        self.written.append(text)
        if not self.accepts:
            return False

        self.text = text
        return True


class BrokenHost:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"host.{name} should not be touched")


@pytest.fixture(autouse=True)
def restore_host() -> Iterator[None]:
    host.set_host(None)
    yield
    host.set_host(None)


def _use_clipboard(fake: FakeClipboard) -> FakeClipboard:
    host.set_host(SimpleNamespace(clipboard=fake))
    return fake


def test_get_without_a_pasteboard_reads_from_the_current_host() -> None:
    _use_clipboard(FakeClipboard("hola"))

    assert clipboard.get() == "hola"


def test_get_maps_missing_host_text_to_an_empty_string() -> None:
    for text in (None, ""):
        _use_clipboard(FakeClipboard(text))
        assert clipboard.get() == ""


def test_get_never_raises_when_the_host_clipboard_fails() -> None:
    _use_clipboard(FakeClipboard(boom=True))
    assert clipboard.get() == ""

    host.set_host(BrokenHost())
    assert clipboard.get() == ""


def test_set_without_a_pasteboard_writes_through_the_current_host() -> None:
    fake = _use_clipboard(FakeClipboard())

    assert clipboard.set("nuevo") is True
    assert fake.written == ["nuevo"]
    assert fake.text == "nuevo"


def test_set_reports_the_host_clipboards_bool_status() -> None:
    _use_clipboard(FakeClipboard(accepts=False))

    assert clipboard.set("nuevo") is False


def test_set_never_raises_when_the_host_clipboard_fails() -> None:
    _use_clipboard(FakeClipboard(boom=True))
    assert clipboard.set("x") is False

    host.set_host(BrokenHost())
    assert clipboard.set("x") is False


def test_explicit_pasteboard_does_not_touch_the_host() -> None:
    host.set_host(BrokenHost())
    board = FakePasteboard("antes")

    assert clipboard.get(board) == "antes"
    assert clipboard.set("despues", board) is True
    assert clipboard.get(board) == "despues"


def test_mac_clipboard_reads_and_writes_a_fake_board() -> None:
    board = FakePasteboard("antes")
    adapter = MacClipboard(board)

    assert adapter.get() == "antes"
    assert adapter.set("hola che") is True
    assert adapter.get() == "hola che"
    assert board.cleared == 1


def test_mac_clipboard_reports_no_text_as_none() -> None:
    assert MacClipboard(FakePasteboard(None)).get() is None
    assert MacClipboard(FakePasteboard(0)).get() is None
    assert MacClipboard(FakePasteboard("")).get() is None


def test_mac_clipboard_reports_write_failure_as_false() -> None:
    assert MacClipboard(FakePasteboard(accepts=False)).set("x") is False


def test_mac_clipboard_never_raises_with_a_failing_board() -> None:
    assert MacClipboard(FakePasteboard(boom=True)).get() is None
    assert MacClipboard(FakePasteboard(boom=True)).set("x") is False


def test_mac_clipboard_adapts_the_board_once_through_the_factory() -> None:
    board = FakePasteboard("antes")
    factory_calls = 0

    def make_board() -> FakePasteboard:
        nonlocal factory_calls
        factory_calls += 1
        return board

    adapter = MacClipboard(board_factory=make_board)

    assert adapter.get() == "antes"
    assert adapter.set("hola che") is True
    assert adapter.get() == "hola che"
    assert factory_calls == 1


def test_mac_clipboard_treats_a_missing_board_as_no_clipboard() -> None:
    factory_calls = 0

    def make_missing_board() -> None:
        nonlocal factory_calls
        factory_calls += 1
        return None

    adapter = MacClipboard(board_factory=make_missing_board)
    host.set_host(SimpleNamespace(clipboard=adapter))

    assert adapter.get() is None
    assert adapter.set("x") is False
    assert adapter.get() is None
    assert factory_calls == 3


def test_mac_clipboard_treats_a_failing_board_factory_as_no_clipboard() -> None:
    def make_failing_board() -> Any:
        raise RuntimeError("no pasteboard")

    adapter = MacClipboard(board_factory=make_failing_board)
    host.set_host(SimpleNamespace(clipboard=adapter))

    assert adapter.get() is None
    assert adapter.set("x") is False


def _leaked_modules(module_name: str, forbidden: tuple[str, ...]) -> list[str]:
    script = (
        "import importlib, sys\n"
        f"importlib.import_module({module_name!r})\n"
        f"print(','.join(name for name in {forbidden!r} if name in sys.modules))\n"
    )
    completed = subprocess.run([sys.executable, "-c", script], cwd=ROOT, capture_output=True,
                               text=True, check=True)

    return [name for name in completed.stdout.strip().split(",") if name]


def test_importing_the_clipboard_facade_loads_no_platform_host() -> None:
    leaked = _leaked_modules("runtime.clipboard", ("AppKit", "runtime.host"))

    assert leaked == []


def test_importing_the_mac_clipboard_adapter_loads_no_appkit() -> None:
    leaked = _leaked_modules("runtime.host.clipboard", ("AppKit",))

    assert leaked == []
