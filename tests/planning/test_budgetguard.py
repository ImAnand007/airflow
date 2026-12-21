from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from runtime.conversation import Conversation
from runtime.escalation import ESCALATION_MODEL
from runtime.intelligence.budget import Allowance
from runtime.intelligence.dispatch import Controls, VisualDispatch
from runtime.intelligence.policy import Policy
from runtime.measurement import Measurement
from runtime.metrics import Store

from tests.planning.test_intelligence import Gateway


def test_a_request_with_a_picture_retries_on_a_backup_that_reads_pictures(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    backup = Gateway("vercel")
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True, lambda: backup.brain)
    dispatch = VisualDispatch(Gateway("openrouter", 429).brain, controls)

    assert list(dispatch.plan("en", "request", None, [], picture="data:image/jpeg;base64,AAAA"))[0].verb == "done"

    measurement.close()
    assert backup.calls == 1


def test_a_request_with_a_system_prompt_retries_on_the_backup(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    backup = Gateway("vercel")
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True, lambda: backup.brain)
    dispatch = VisualDispatch(Gateway("openrouter", 429).brain, controls)

    assert list(dispatch.plan("en", "request", None, [], system="short instructions"))[0].verb == "done"

    measurement.close()
    assert backup.calls == 1


def test_a_conversation_retries_on_the_backup_as_a_new_exchange(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    backup = Gateway("vercel")
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True, lambda: backup.brain)
    dispatch = VisualDispatch(Gateway("openrouter", 429).brain, controls)
    conversation = Conversation("instructions")

    assert list(dispatch.plan("en", "request", None, [], conversation=conversation))[0].verb == "done"

    measurement.close()
    assert backup.calls == 1
    assert conversation.rounds == 1


def test_a_backup_that_cannot_read_pictures_is_sent_the_request_without_one(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    backup = Gateway("openrouter", model="deepseek/deepseek-v4-pro")
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True, lambda: backup.brain)
    dispatch = VisualDispatch(Gateway("openrouter", 429).brain, controls)

    assert list(dispatch.plan("en", "request", None, [], picture="data:image/jpeg;base64,AAAA"))[0].verb == "done"

    measurement.close()
    assert backup.calls == 1
    assert "image_url" not in backup.requests[0].content.decode()


def test_a_quota_failure_leaves_the_limit_available_to_the_backup(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    backup = Gateway("vercel")
    policy = Policy(limit_cents=100)
    allowance = Allowance(path, lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
    controls = Controls(policy, allowance, measurement, lambda: True, lambda: backup.brain)
    dispatch = VisualDispatch(Gateway("openrouter", 429).brain, controls)

    assert list(dispatch.plan("en", "request", None, []))[0].verb == "done"

    measurement.close()
    assert backup.calls == 1
    with sqlite3.connect(path) as database:
        row = database.execute("SELECT usd, pending, incomplete FROM allowance").fetchone()
    assert row[0] == pytest.approx(0.000055)
    assert row[1:] == (0, 0)


def test_a_known_charge_under_the_limit_leaves_the_month_usable(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    allowance = Allowance(path, lambda: datetime(2026, 12, 1, tzinfo=timezone.utc))
    policy = Policy(limit_cents=100)

    month = allowance.reserve(policy)
    allowance.settle(month, 0.10)

    assert allowance.reserve(policy) == month


def test_an_upgraded_call_is_recorded_under_the_upgraded_model(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    measurement = Measurement(Store(path))
    controls = Controls(Policy(), Allowance(path), measurement, lambda: True)
    dispatch = VisualDispatch(Gateway("openrouter").brain, controls)

    dispatch.escalate(ESCALATION_MODEL)
    list(dispatch.plan("en", "request", None, []))

    measurement.close()
    with sqlite3.connect(path) as database:
        model = database.execute("SELECT model FROM events").fetchone()[0]
    assert model == ESCALATION_MODEL
