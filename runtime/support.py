import ntpath
import os
import sys
from collections.abc import Mapping

DARWIN_PLATFORM = "darwin"
FOLDER_NAME = "Freefall"
LEGACY_FOLDER_NAME = "che"
MAC_APPLICATION_SUPPORT = os.path.join("~", "Library", "Application Support")
WINDOWS_APPDATA_VARIABLE = "APPDATA"
WINDOWS_HOME_FOLDER = os.path.join("~", "AppData", "Roaming")
WINDOWS_PLATFORM = "win32"


def _is_unsafe_windows_root(root: str) -> bool:
    """Whether `root` is not the local, absolute, drive-rooted folder a settings path may use."""
    if root.startswith(("\\\\", "//")):
        return True

    drive, tail = ntpath.splitdrive(root)
    if not ntpath.isabs(root) or len(drive) != 2 or not drive[0].isalpha():
        return True

    if not tail.strip("\\/"):
        return True

    return ".." in tail.replace("/", "\\").split("\\")


def _windows_root(variables: Mapping[str, str]) -> str:
    """The Windows settings folder: `%APPDATA%` when it is safe, else the user's roaming folder."""
    app_data = variables.get(WINDOWS_APPDATA_VARIABLE, "")
    if not _is_unsafe_windows_root(app_data):
        return app_data

    return os.path.expanduser(WINDOWS_HOME_FOLDER)


def _application_support(platform: str, variables: Mapping[str, str]) -> str:
    """The folder that holds the user's application folders for `platform`."""
    if platform == WINDOWS_PLATFORM:
        return _windows_root(variables)

    return MAC_APPLICATION_SUPPORT


def _settings_root(platform: str, variables: Mapping[str, str]) -> str:
    """The user's Freefall folder for `platform`."""
    support_folder = _application_support(platform, variables)

    return os.path.expanduser(os.path.join(support_folder, FOLDER_NAME))


def _legacy_file(name: str) -> str:
    return os.path.expanduser(os.path.join(MAC_APPLICATION_SUPPORT, LEGACY_FOLDER_NAME, name))


APPLICATION_SUPPORT = _application_support(sys.platform, os.environ)


def user_file(name: str) -> str:
    r"""Where the user's file `name` is read and written.

    It is in Freefall's folder: on Windows `%APPDATA%\Freefall`, under the Mac application
    support folder elsewhere. A file found only in the older `che` folder stays there and keeps
    being used there on the Mac: nothing is moved, copied or deleted. Other platforms never read
    that old folder.

    Args:
        name: The file's name inside the folder, such as `"settings.json"`.
    """
    return user_file_for(name, sys.platform, os.environ)


def user_file_for(name: str, platform: str, variables: Mapping[str, str]) -> str:
    """Where the user's file `name` is read and written for `platform` and its environment.

    Args:
        name: The file's name inside the folder.
        platform: A `sys.platform` value.
        variables: The environment that holds the platform's settings root, such as `APPDATA`.

    Returns:
        The path of the file, the older `che` one when only it exists under the Mac folder.
    """
    current = os.path.join(_settings_root(platform, variables), name)
    if platform != DARWIN_PLATFORM:
        return current

    legacy = _legacy_file(name)
    if os.path.exists(legacy) and not os.path.exists(current):
        return legacy

    return current
