from __future__ import annotations

from types import SimpleNamespace

import pytest

from transcription.second import SecondOpinion


class Model:
    def __init__(self, text: str) -> None:
        self.text = text

    def stream(self) -> Model:
        return self

    def feed(self, chunk: object) -> list[object]:
        return []

    def finish(self) -> SimpleNamespace:
        return SimpleNamespace(text=self.text)


def understands_command(text: str, lang: str) -> bool:
    return text.startswith("Abri")


def test_a_per_language_failure_is_reported_once_without_exception_text(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from transcription import second

    second._REPORTED.clear()

    def load(code: str) -> Model:
        if code == "es":
            raise RuntimeError("raw exception detail with private audio")
        return Model("Abri Safari.")

    opinion = SecondOpinion(understands_command, ["es", "en"], load=load)

    assert opinion.better([b"private audio bytes"], "nada", "es") == ("Abri Safari.", "en")
    assert opinion.better([b"private audio bytes"], "nada", "es") == ("Abri Safari.", "en")

    said = capsys.readouterr().err
    assert said.count("per-language model") == 1
    assert "RuntimeError" in said
    assert "raw exception detail" not in said
    assert "private audio bytes" not in said


def test_a_per_language_failure_still_tries_the_next_hearing(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from transcription import second

    second._REPORTED.clear()
    asked: list[str] = []

    def last(chunks: list, code: str) -> str:
        asked.append(code)
        return "Abri Safari."

    def load(code: str) -> Model:
        raise ImportError("torch is not installed")

    opinion = SecondOpinion(understands_command, ["es"], load=load, last=last)

    assert opinion.better([b"a"], "nada", "es") == ("Abri Safari.", "es")
    assert asked == ["es"]

    said = capsys.readouterr().err
    assert "per-language model" in said
    assert "ImportError" in said
    assert "torch is not installed" not in said


def test_a_whole_sentence_failure_withholds_exception_text(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from transcription import second

    second._REPORTED.clear()

    def whole(chunks: list, code: str) -> str:
        raise RuntimeError("raw exception detail with private audio")

    opinion = SecondOpinion(understands_command, ["es"], whole=whole)

    assert opinion.better([b"private audio bytes"], "nada", "es") is None
    assert opinion.better([b"private audio bytes"], "nada", "es") is None

    said = capsys.readouterr().err
    assert said.count("whole-sentence model") == 1
    assert "RuntimeError" in said
    assert "raw exception detail" not in said
    assert "private audio bytes" not in said
