from __future__ import annotations

import io

import pytest

from runtime.planner import LOOK_LINE, _read_prompt_file, system_prompt
from runtime.prompt import PICTURE_LINES


class FakeFiles:
    def __init__(self, contents: dict[str, str]) -> None:
        self.contents = contents
        self.reads: list[str] = []

    def __call__(self, path: str, encoding: str = "utf-8") -> io.StringIO:
        self.reads.append(path)
        return io.StringIO(self.contents[path])


def test_an_unchanged_prompt_file_is_read_once() -> None:
    files = FakeFiles({"fake://planner.txt": "  planner instructions \n"})
    signature = (1, 10, 100)

    first = _read_prompt_file("fake://planner.txt", signature, files)
    second = _read_prompt_file("fake://planner.txt", signature, files)

    assert first == second == "planner instructions"
    assert files.reads == ["fake://planner.txt"]


def test_a_changed_prompt_file_is_read_again() -> None:
    path = "fake://changed.txt"
    files = FakeFiles({path: "first version"})
    first = _read_prompt_file(path, (1, 10, 13), files)

    files.contents[path] = "second version"
    second = _read_prompt_file(path, (1, 11, 14), files)
    third = _read_prompt_file(path, (1, 11, 14), files)

    assert (first, second, third) == ("first version", "second version", "second version")
    assert files.reads == [path, path]


def test_two_prompt_files_with_the_same_signature_keep_their_own_text() -> None:
    files = FakeFiles({"fake://one.txt": "one", "fake://two.txt": "two"})
    signature = (1, 10, 3)

    first = _read_prompt_file("fake://one.txt", signature, files)
    second = _read_prompt_file("fake://two.txt", signature, files)

    assert (first, second) == ("one", "two")


def test_system_prompt_reapplies_the_look_filter_without_caching_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    with_look = system_prompt()

    monkeypatch.setenv("FREEFALL_LOOK", "0")
    without_look = system_prompt()

    assert system_prompt() == without_look
    assert any(line.startswith(LOOK_LINE) for line in with_look.splitlines())
    assert not any(line.startswith(LOOK_LINE) for line in without_look.splitlines())


def test_every_line_about_pictures_is_left_out_when_none_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_LOOK", "1")
    with_look, without_look = system_prompt(), system_prompt(allow_picture=False)

    assert all(any(line.startswith(start) for line in with_look.splitlines()) for start in PICTURE_LINES)
    assert "look first" not in without_look and "rulers" not in without_look
