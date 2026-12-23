from __future__ import annotations

import pytest

from runtime import panes


@pytest.mark.parametrize(("release", "pane"), [
    ("14.6.1", "Accessibility"),
    ("26.3", "Accessibility"),
    ("27", "Device Control and Data Access"),
    ("27.2.1", "Device Control and Data Access"),
    ("27.3", "System & App Protection Override"),
    ("28.0", "System & App Protection Override"),
    ("", "Accessibility"),
])
def test_the_permission_to_use_other_apps_is_named_as_each_macos_names_it(release: str, pane: str) -> None:
    assert panes.accessibility_pane(release) == pane
