from __future__ import annotations

import platform
import re

PRIVACY_PANE = "System Settings > Privacy & Security"
ACCESSIBILITY = "Accessibility"
DEVICE_CONTROL = "Device Control and Data Access"
PROTECTION_OVERRIDE = "System & App Protection Override"
RENAMED_IN = (27, 0)
SPLIT_IN = (27, 3)                  # since then "Accessibility" is another pane, which does not let an app act


def accessibility_pane(release: str | None = None) -> str:
    """The name a release of macOS gives the permission to read and use other apps.

    Args:
        release: The version as macOS tells it ("27.3.1"); this Mac's own when None.
    """
    told = platform.mac_ver()[0] if release is None else release
    numbers = re.match(r"(\d+)(?:\.(\d+))?", told)
    if numbers is None:
        return ACCESSIBILITY

    version = (int(numbers[1]), int(numbers[2] or 0))
    if version >= SPLIT_IN:
        return PROTECTION_OVERRIDE

    return DEVICE_CONTROL if version >= RENAMED_IN else ACCESSIBILITY
