import os

APPLICATION_SUPPORT = os.path.join("~", "Library", "Application Support")
FOLDER_NAME = "Freefall"
LEGACY_FOLDER_NAME = "che"


def user_file(name: str) -> str:
    """Where the user's file `name` is read and written.

    It is in Freefall's folder, the one the Mac client uses. A file found only in the older `che`
    folder stays there and keeps being used there: nothing is moved, copied or deleted.

    Args:
        name: The file's name inside the folder, such as `"settings.json"`.
    """
    current = os.path.expanduser(os.path.join(APPLICATION_SUPPORT, FOLDER_NAME, name))
    legacy = os.path.expanduser(os.path.join(APPLICATION_SUPPORT, LEGACY_FOLDER_NAME, name))
    if os.path.exists(legacy) and not os.path.exists(current):
        return legacy

    return current
