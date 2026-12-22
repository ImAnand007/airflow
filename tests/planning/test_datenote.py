from __future__ import annotations

import pytest

from runtime import keys
from runtime.session_types import FrontContext
from runtime.sessionfront import PAGE_DATE_ORDER, SessionFront
from runtime.snapshot import Snapshot


class Front(SessionFront):
    """A front with no save panel in it."""

    reader = None


@pytest.mark.parametrize("url", ["https://example.org/stay", None])
def test_only_in_a_page_a_planner_is_told_that_a_date_field_may_show_an_order_of_its_own(url: str | None) -> None:
    said = Front()._where(Snapshot({"name": "Browser"}), True, FrontContext(url))

    assert (PAGE_DATE_ORDER in said) == bool(url and keys.date_order())
