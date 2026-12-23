from __future__ import annotations

import re
from pathlib import Path

import pytest

from benchmark.instant.cases import LANGUAGES, load
from benchmark.instant.replay import replay
from benchmark.instant.schema import Verdict

ROOT = Path(__file__).resolve().parents[2]
RIGHT_IN_README = {"es": r"(\d+) of 62 right in Spanish", "en": r"(\d+) of 62 in English"}
FALSE_TRIGGERS_IN_BENCHMARKS = r"\| `heldout {language}` \|.*\| (\d+) of 25 \|\n"
RESULT_ON_THE_DEFAULT_MODEL = {
    "README.md": ["on the balanced model solved 3"],
    "documentation/BENCHMARKS.md": ["on the balanced model | 3 of 10"],
    "site/lib/copy.ts": ["on the balanced model solved 3", "con el modelo equilibrado resolvió 3"],
}


def _text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def _published(pattern: str, path: str) -> int:
    found = re.search(pattern, _text(path))
    assert found, f"{path} no longer says {pattern}"

    return int(found.group(1))


def test_the_readme_and_the_site_give_every_full_pass_of_the_report() -> None:
    passes = re.findall(r"^\| \d \|.*\| (\d+) of 15 \|", _text("documentation/BENCHMARKS.md"), re.MULTILINE)

    assert len(passes) == 4
    assert f"{', '.join(passes[:-1])} and {passes[-1]} of 15" in _text("README.md")
    assert re.findall(r"passed: (\d+), total: 15 ", _text("site/lib/numbers.ts")) == passes


@pytest.mark.parametrize("path", list(RESULT_ON_THE_DEFAULT_MODEL))
def test_a_page_with_the_passes_also_tells_what_the_default_model_solved(path: str) -> None:
    text = " ".join(_text(path).split())

    assert [said for said in RESULT_ON_THE_DEFAULT_MODEL[path] if said not in text] == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_published_everyday_commands_are_no_better_than_what_a_reader_gets(language: str) -> None:
    outcomes = replay(load("heldout", [language]))
    right = sum(outcome.is_instant for outcome in outcomes)
    false_triggers = sum(not outcome.case.is_command and outcome.verdict is Verdict.WRONG for outcome in outcomes)

    assert right >= _published(RIGHT_IN_README[language], "README.md")
    assert false_triggers <= _published(FALSE_TRIGGERS_IN_BENCHMARKS.format(language=language),
                                        "documentation/BENCHMARKS.md")
