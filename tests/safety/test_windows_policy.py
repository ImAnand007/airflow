from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
import yaml

from runtime import axtree, site_catalog
from runtime import lang as L
from runtime.host import platformdata


def _read_shipped(name: str) -> dict:
    with open(os.path.join(L.ROOT, "data", name), encoding="utf-8") as stream:
        return yaml.safe_load(stream) or {}


def _inject_configuration(platform: str) -> dict:
    site_catalog.reset_configuration()
    return site_catalog.config(loader=lambda: site_catalog._read_configuration(platform))


@pytest.fixture(autouse=True)
def _isolated_configuration() -> Iterator[None]:
    site_catalog.reset_configuration()
    yield
    site_catalog.reset_configuration()


def test_the_windows_overlay_names_browsers_private_apps_terminals_and_messaging() -> None:
    fast = platformdata.read_overlay("fast", "win32")
    safety = platformdata.read_overlay("safety", "win32")

    assert "chrome.exe" in fast["browser_bundles"]
    assert "whatsapp.exe" in fast["private_bundles"]
    assert "signal.exe" in fast["private_bundles"]
    assert "cmd.exe" in safety["terminal_bundles"]
    assert "telegram.exe" in safety["messaging_bundles"]


def test_a_platform_without_an_overlay_adds_nothing() -> None:
    for platform in ("darwin", "linux", "freebsd"):
        assert platformdata.read_overlay("fast", platform) == {}
        assert platformdata.read_overlay("safety", platform) == {}


def test_a_platform_without_an_overlay_keeps_the_base_mapping_untouched() -> None:
    base = {"terminal_bundles": ["com.apple.Terminal"]}

    assert platformdata.merge_with_overlay(base, "safety", "darwin") is base


def test_mutating_a_read_overlay_does_not_change_the_cached_data() -> None:
    platformdata.read_overlay("fast", "win32")["private_bundles"].append("intruder.exe")

    assert "intruder.exe" not in platformdata.read_overlay("fast", "win32")["private_bundles"]


def test_mutating_a_merged_overlay_does_not_change_the_cached_next_one() -> None:
    first = platformdata.merge_with_overlay({}, "fast", "win32")
    first["private_bundles"].append("intruder.exe")

    second = platformdata.merge_with_overlay({}, "fast", "win32")

    assert "intruder.exe" not in second["private_bundles"]


def test_the_windows_catalogue_lists_executables_lowercase_with_the_exe_suffix() -> None:
    browsers = platformdata.read_overlay("fast", "win32")["browser_bundles"]

    assert browsers == [
        "chrome.exe",
        "msedge.exe",
        "firefox.exe",
        "brave.exe",
        "arc.exe",
        "opera.exe",
        "vivaldi.exe",
    ]


def test_the_windows_catalogue_recognizes_browsers_and_private_apps() -> None:
    configuration = _inject_configuration("win32")

    assert "msedge.exe" in configuration["browser_bundles"]
    assert "whatsapp.exe" in configuration["private_bundles"]
    assert "com.google.Chrome" in configuration["browser_bundles"]


def test_windows_browsers_are_recognized_but_get_no_browser_scripting() -> None:
    configuration = _inject_configuration("win32")

    assert configuration["browser_scripting"] == {}
    for executable in configuration["browser_bundles"]:
        assert executable not in configuration["browser_scripting"]


def test_the_mac_catalogue_keeps_the_shipped_browser_and_scripting_values() -> None:
    base = _read_shipped("fast.yaml")
    configuration = _inject_configuration("darwin")

    assert configuration["browser_bundles"] == base["browser_bundles"]
    assert configuration["browser_scripting"] == base["browser_scripting"]
    assert configuration["private_bundles"] == {str(entry).lower() for entry in base["private_bundles"]}
    assert "chrome.exe" not in configuration["browser_bundles"]


def test_the_windows_private_apps_stay_off_the_cloud() -> None:
    _inject_configuration("win32")
    assert site_catalog.is_private_host(None, "whatsapp.exe") is True

    _inject_configuration("darwin")
    assert site_catalog.is_private_host(None, "whatsapp.exe") is False


def test_the_windows_safety_rules_cover_terminals_messaging_and_credentials() -> None:
    rules = axtree.safety_rules("win32")

    assert "cmd.exe" in rules["terminal_bundles"]
    assert "whatsapp.exe" in rules["messaging_bundles"]
    assert "IsPassword" in rules["secure_subroles"]


def test_the_windows_risk_hotkeys_recognize_literal_control() -> None:
    rules = axtree.safety_rules("win32")

    assert "ctrl+enter" in rules["risky_keys"]["send"]
    assert "ctrl+backspace" in rules["risky_keys"]["delete"]


def test_the_windows_rules_keep_the_neutral_mac_rules() -> None:
    rules = axtree.safety_rules("win32")

    assert "com.apple.Terminal" in rules["terminal_bundles"]
    assert "cmd+enter" in rules["risky_keys"]["send"]
    assert "AXSecureTextField" in rules["secure_subroles"]


def test_the_mac_safety_rules_keep_the_shipped_values() -> None:
    base = _read_shipped("safety.yaml")
    rules = axtree.safety_rules("darwin")

    assert rules["terminal_bundles"] == base["terminal_bundles"]
    assert rules["messaging_bundles"] == base["messaging_bundles"]
    assert rules["risky_keys"] == base["risky_keys"]
    assert rules["secure_subroles"] == base["secure_subroles"]
    assert "cmd.exe" not in rules["terminal_bundles"]
