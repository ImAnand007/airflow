from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "scripts" / "local_brain.sh"
SERVER = """#!/bin/sh
if [ "$1" = "--help" ]; then
  echo "--spec-type none,draft-simple,draft-fast,draft-fast2,ngram-simple   kinds of speculative decoding" >&2
  exit 0
fi
printf '%s\\n' "$@"
"""

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="a shell script")


def started_with(tmp_path: Path, model: str) -> subprocess.CompletedProcess[str]:
    server = tmp_path / "bin" / "llama-server"
    server.parent.mkdir()
    server.write_text(SERVER, encoding="utf-8")
    server.chmod(0o755)
    environment = {**os.environ, "PATH": f"{server.parent}:/usr/bin:/bin"}

    return subprocess.run(["/bin/sh", str(SCRIPT), model], cwd=tmp_path, env=environment, capture_output=True,
                          text=True, check=False)


def option(arguments: list[str], name: str) -> str | None:
    return arguments[arguments.index(name) + 1] if name in arguments else None


def test_the_server_starts_with_the_model_it_is_given_where_freefall_looks_for_it(tmp_path: Path) -> None:
    (tmp_path / "my models").mkdir()
    (tmp_path / "my models" / "any.gguf").touch()

    arguments = started_with(tmp_path, "my models/any.gguf").stdout.splitlines()

    assert option(arguments, "-m") == "my models/any.gguf"
    assert (option(arguments, "--host"), option(arguments, "--port")) == ("127.0.0.1", "8177")
    assert "-md" not in arguments


def test_little_thinking_is_asked_of_the_template_and_never_cut_by_a_budget_of_nothing(tmp_path: Path) -> None:
    (tmp_path / "any.gguf").touch()

    arguments = started_with(tmp_path, "any.gguf").stdout.splitlines()

    assert json.loads(option(arguments, "--chat-template-kwargs") or "") == {
        "enable_thinking": False, "reasoning_effort": "low"}
    assert "--reasoning-budget" not in arguments


@pytest.mark.parametrize(("draft", "kind"), [
    ("Any-FAST2-Draft-Q8.gguf", "draft-fast2"), ("any-fast-draft.gguf", "draft-fast"),
    ("any-draft.gguf", "draft-simple"),
])
def test_a_draft_beside_the_model_is_used_as_the_kind_its_name_tells(tmp_path: Path, draft: str, kind: str) -> None:
    (tmp_path / "any.gguf").touch()
    (tmp_path / draft).touch()

    arguments = started_with(tmp_path, "any.gguf").stdout.splitlines()

    assert option(arguments, "-md") == f"./{draft}"
    assert option(arguments, "--spec-type") == kind


def test_a_model_that_is_not_there_is_said_and_nothing_starts(tmp_path: Path) -> None:
    result = started_with(tmp_path, "missing.gguf")

    assert result.returncode == 1 and result.stdout == ""
    assert "missing.gguf" in result.stderr
