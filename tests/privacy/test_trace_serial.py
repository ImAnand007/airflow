from __future__ import annotations

import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from runtime.usage_log import Trace, _create_trace_file, usage_row


def request_messages(text: str) -> list[dict[str, object]]:
    return [{"role": "user", "content": text}]


def trace_files(folder: Path) -> tuple[list[Path], list[Path]]:
    return sorted(folder.glob("*-request.txt")), sorted(folder.glob("*-answer.txt"))


def run_trace(trace: Trace, prompt: str, answer: str, barrier: threading.Barrier) -> None:
    trace.request(request_messages(prompt))
    barrier.wait(timeout=5)
    trace.answer(answer)


def test_trace_start_writes_a_paired_request_and_answer_with_one_id(tmp_path: Path) -> None:
    trace = Trace.start(request_messages("hello"), environ={"FREEFALL_TRACE": str(tmp_path)})

    trace.answer("world")

    requests, answers = trace_files(tmp_path)
    assert len(requests) == len(answers) == 1
    request_id = requests[0].name.removesuffix("-request.txt")
    assert request_id and request_id.isalnum()
    assert answers[0].name == f"{request_id}-answer.txt"
    assert requests[0].read_text(encoding="utf-8") == "hello"
    assert answers[0].read_text(encoding="utf-8") == "world"


@pytest.mark.parametrize("environ", [{}, {"FREEFALL_TRACE": ""}])
def test_trace_start_writes_nothing_without_opt_in(environ: dict[str, str], tmp_path: Path) -> None:
    trace = Trace.start(request_messages("hello"), environ=environ)

    trace.answer("world")

    assert list(tmp_path.iterdir()) == []


def test_trace_files_are_private(tmp_path: Path) -> None:
    trace = Trace(str(tmp_path))
    trace.request(request_messages("hello"))
    trace.answer("world")

    requests, answers = trace_files(tmp_path)
    for path in [*requests, *answers]:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_trace_request_keeps_text_without_picture_payload(tmp_path: Path) -> None:
    content = [
        {"type": "text", "text": "describe this"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,PRIVATE"}},
    ]
    trace = Trace(str(tmp_path))

    trace.request([{"role": "user", "content": content}])

    text = next(tmp_path.glob("*-request.txt")).read_text(encoding="utf-8")
    assert "describe this" in text
    assert "data:image" not in text
    assert "PRIVATE" not in text


def test_concurrent_interleaved_traces_keep_their_own_pairs(tmp_path: Path) -> None:
    first = Trace(str(tmp_path))
    second = Trace(str(tmp_path))
    barrier = threading.Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(run_trace, first, "first prompt", "first answer", barrier),
            executor.submit(run_trace, second, "second prompt", "second answer", barrier),
        ]
        for future in futures:
            future.result()

    requests, answers = trace_files(tmp_path)
    assert len(requests) == len(answers) == 2
    pairs = {
        path.read_text(encoding="utf-8"): (
            tmp_path / f"{path.name.removesuffix('-request.txt')}-answer.txt"
        ).read_text(encoding="utf-8")
        for path in requests
    }
    assert pairs == {"first prompt": "first answer", "second prompt": "second answer"}


def test_trace_ids_are_unique_when_the_folder_is_reused(tmp_path: Path) -> None:
    for index in range(2):
        trace = Trace(str(tmp_path))
        trace.request(request_messages(f"prompt {index}"))
        trace.answer(f"answer {index}")

    requests, answers = trace_files(tmp_path)
    assert len(requests) == len(answers) == 2
    assert len({path.name.removesuffix("-request.txt") for path in requests}) == 2


def test_trace_creation_does_not_overwrite_an_existing_file(tmp_path: Path) -> None:
    existing = tmp_path / "existing-request.txt"
    existing.write_text("keep", encoding="utf-8")

    created = _create_trace_file(str(tmp_path), existing.name, "new")

    assert created is False
    assert existing.read_text(encoding="utf-8") == "keep"


def test_trace_creation_does_not_follow_a_symlink_target(tmp_path: Path) -> None:
    target = tmp_path / "target.txt"
    target.write_text("safe", encoding="utf-8")
    link = tmp_path / "link-request.txt"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are unavailable")

    created = _create_trace_file(str(tmp_path), link.name, "overwrite")

    assert created is False
    assert target.read_text(encoding="utf-8") == "safe"
    assert link.is_symlink()


def test_trace_write_failure_does_not_crash_the_command(tmp_path: Path) -> None:
    occupied = tmp_path / "occupied"
    occupied.write_text("not a directory", encoding="utf-8")
    trace = Trace.start(request_messages("hello"), environ={"FREEFALL_TRACE": str(occupied)})

    trace.answer("world")

    assert occupied.read_text(encoding="utf-8") == "not a directory"


def test_usage_row_keeps_the_metadata_interface() -> None:
    call = SimpleNamespace(
        provider="openrouter",
        model="model",
        effective_route="default",
        has_picture=False,
        prompt_tokens=1,
        cached_tokens=0,
        completion_tokens=2,
        cost_usd=0.01,
        ms_first_token=1.0,
        ms_first_line=2.0,
        ms_total=3.0,
    )

    row = usage_row(call, "en", True)

    assert set(row) == {
        "t",
        "lang",
        "provider",
        "model",
        "routing",
        "picture",
        "cloud",
        "prompt_tokens",
        "cached_tokens",
        "completion_tokens",
        "cost_usd",
        "ms_first_token",
        "ms_first_line",
        "ms_total",
        "elements_sent",
        "elements_dropped",
        "picture_omitted",
        "cut",
        "tier",
    }
