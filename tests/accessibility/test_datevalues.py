from __future__ import annotations

from datetime import datetime

import pytest

from runtime import widget
from tests.accessibility.test_widgets import read, window
from tests.support.moments import NativeDate


@pytest.mark.parametrize("role", ["AXDateTimeArea", "AXDateField", "AXTimeField"])
def test_a_date_control_shows_the_moment_the_mac_holds_as_a_date(role: str) -> None:
    nodes = window(["due"])
    nodes["due"] = {"AXRole": role, "AXTitle": "Due", "AXFrame": [10, 10, 200, 20],
                    "AXValue": NativeDate(datetime(2027, 3, 5, 9, 30, 12))}

    assert read(nodes).get(1).line(values=True) == '#1 datefield "Due" = "2027-03-05 09:30"'


def test_a_changed_date_counts_as_a_change_of_its_control() -> None:
    assert widget.is_stateful("datefield")
