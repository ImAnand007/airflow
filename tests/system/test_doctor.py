from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from runtime import doctor, lang, unaided
from runtime.doctor import Account, Findings, Speech

GRANTED = {"accessibility": True, "input_monitoring": True, "microphone": True}
READY = Account("key", True)
NEWCOMER = Findings(GRANTED, has_selector=False, speech=Speech.DOWNLOADED_ON_START, account=Account())


def test_a_new_mac_is_told_what_is_missing_and_how_to_connect_an_account() -> None:
    lines = doctor.report(NEWCOMER, "es")

    assert lang.warning_words("es", unaided.ALONE_WARNING_KEY) in lines
    assert "runtime.secrets OPENROUTER_API_KEY" in lines[-1]
    assert any("the first start downloads it" in line for line in lines)


def test_an_account_is_enough_to_start_without_the_packs() -> None:
    connected = replace(NEWCOMER, account=READY)

    assert lang.warning_words("en", unaided.WITH_PLANNER_WARNING_KEY) in doctor.report(connected, "en")
    assert doctor.next_step(connected).startswith(f"start it with {doctor.RUN_COMMAND}")


def test_the_packs_are_enough_to_start_without_an_account() -> None:
    installed = replace(NEWCOMER, has_selector=True, speech=Speech.INSTALLED)

    assert doctor.next_step(installed).startswith("start it with")
    assert not any(unaided.start_words("en", False) == line for line in doctor.report(installed, "en"))


@pytest.mark.parametrize(("name", "pane"), [("input_monitoring", "Input Monitoring"), ("accessibility", "Accessibility")])
def test_a_permission_that_was_refused_comes_before_anything_else(name: str, pane: str) -> None:
    refused = replace(NEWCOMER, permissions={**GRANTED, name: False}, release="26.0")

    assert pane in doctor.next_step(refused)


def test_the_next_step_names_the_pane_this_macos_has() -> None:
    refused = replace(NEWCOMER, permissions={**GRANTED, "accessibility": False}, release="27.3")

    assert "> System & App Protection Override," in doctor.next_step(refused)


def test_a_permission_macos_does_not_tell_is_not_reported_as_refused() -> None:
    unknown = replace(NEWCOMER, permissions={**GRANTED, "microphone": None}, account=READY)

    assert unknown.refused() == [] and doctor.next_step(unknown).startswith("start it with")


def test_an_account_whose_key_is_not_stored_is_told_which_key_to_store() -> None:
    unkeyed = replace(NEWCOMER, account=Account("gemini", False, "GEMINI_API_KEY"))

    assert "NOT READY" in "\n".join(doctor.report(unkeyed, "en"))
    assert "runtime.secrets GEMINI_API_KEY" in doctor.next_step(unkeyed)


@pytest.mark.parametrize("name", ["claude", "chatgpt"])
def test_a_program_that_is_not_installed_is_never_told_to_store_a_key(
        name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIRFLOW_CLOUD", "1")
    monkeypatch.setenv("AIRFLOW_PLANNER", name)
    monkeypatch.setenv("PATH", str(tmp_path))

    step = doctor.next_step(replace(NEWCOMER, account=doctor._account()))

    assert step.startswith(f"install the {name} program") and "runtime.secrets" not in step


def test_offline_mode_without_the_speech_model_says_what_to_change() -> None:
    offline = replace(NEWCOMER, speech=Speech.MISSING, account=READY)

    assert "HF_HUB_OFFLINE" in doctor.next_step(offline)
