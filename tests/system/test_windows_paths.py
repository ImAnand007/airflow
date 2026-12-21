import os
import sys

import pytest

from runtime import support

WINDOWS_APPDATA = r"C:\Users\example\AppData\Roaming"
NAME = "settings.json"
UNSAFE_WINDOWS_ROOTS = [
    "AppData\\Roaming",
    "",
    "/tmp/evil",
    "\\AppData",
    r"C:\Users\example\..\Windows",
    r"\\server\share\Roaming",
    r"\\?\C:\Users\example",
    r"\\.\C:\Users\example",
    "//server/share/Roaming",
    r"C:AppData",
    r"C:",
    "C:\\",
]


def windows_path(variables: dict[str, str]) -> str:
    return support.user_file_for(NAME, "win32", variables)


def windows_home_file(home: str) -> str:
    return os.path.join(home, "AppData", "Roaming", support.FOLDER_NAME, NAME)


def mac_file(home: str, folder: str) -> str:
    return os.path.join(home, "Library", "Application Support", folder, NAME)


def test_an_absolute_appdata_root_holds_the_settings_folder() -> None:
    variables = {"APPDATA": WINDOWS_APPDATA}

    assert windows_path(variables) == os.path.join(WINDOWS_APPDATA, support.FOLDER_NAME, NAME)


@pytest.mark.parametrize("app_data", UNSAFE_WINDOWS_ROOTS)
def test_an_unsafe_or_relative_appdata_root_falls_back_to_the_windows_home(tmp_path, monkeypatch, app_data):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert windows_path({"APPDATA": app_data}) == windows_home_file(str(tmp_path))


def test_a_missing_appdata_root_falls_back_to_the_windows_home(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert windows_path({}) == windows_home_file(str(tmp_path))


def test_windows_never_reads_the_older_mac_folder(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    legacy = mac_file(str(tmp_path), support.LEGACY_FOLDER_NAME)
    os.makedirs(os.path.dirname(legacy), exist_ok=True)
    with open(legacy, "w", encoding="utf-8") as file:
        file.write("old")

    assert windows_path({"APPDATA": WINDOWS_APPDATA}) == os.path.join(WINDOWS_APPDATA, support.FOLDER_NAME, NAME)


def test_the_mac_layout_uses_the_application_support_folder(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))

    assert support.user_file_for(NAME, "darwin", {}) == mac_file(str(tmp_path), support.FOLDER_NAME)


def test_a_platform_that_is_not_windows_keeps_a_file_only_in_the_older_folder(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    legacy = mac_file(str(tmp_path), support.LEGACY_FOLDER_NAME)
    os.makedirs(os.path.dirname(legacy), exist_ok=True)
    with open(legacy, "w", encoding="utf-8") as file:
        file.write("old")

    assert support.user_file_for(NAME, "linux", {}) == legacy


def test_the_shared_application_support_folder_follows_the_running_platform() -> None:
    assert support.APPLICATION_SUPPORT == support._application_support(sys.platform, os.environ)


def test_the_shared_folder_is_the_windows_root_that_other_callers_use() -> None:
    variables = {"APPDATA": WINDOWS_APPDATA}

    assert support._application_support("win32", variables) == WINDOWS_APPDATA
    assert support._settings_root("win32", variables) == os.path.join(WINDOWS_APPDATA, support.FOLDER_NAME)


def test_the_mac_application_support_folder_is_unchanged() -> None:
    assert support._application_support("darwin", {}) == os.path.join("~", "Library", "Application Support")


def test_a_file_only_in_the_older_folder_is_used_under_the_mac_layout(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    legacy = mac_file(str(tmp_path), support.LEGACY_FOLDER_NAME)
    os.makedirs(os.path.dirname(legacy), exist_ok=True)
    with open(legacy, "w", encoding="utf-8") as file:
        file.write("old")

    assert support.user_file_for(NAME, "darwin", {}) == legacy


def test_the_default_file_uses_the_running_platform_and_environment() -> None:
    assert support.user_file(NAME) == support.user_file_for(NAME, sys.platform, os.environ)
