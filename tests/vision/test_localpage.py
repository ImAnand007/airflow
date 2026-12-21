from __future__ import annotations

import pytest

from runtime.binding import Binding
from runtime.picturebudget import take_context
from runtime.snapshot import Snapshot

APP = {"pid": 4, "bundle_id": "org.example.browser"}


def _page(url: str) -> Snapshot:
    return Snapshot(app=APP, window="Board", binding=Binding("window", (0,), "page", url))


@pytest.mark.parametrize("url", ["http://localhost:3000/board", "http://localhost/", "http://127.0.0.1:3000/board"])
def test_a_page_served_by_this_machine_can_be_pictured(url: str) -> None:
    assert take_context(_page(url)) is not None


@pytest.mark.parametrize("url", ["http://intranet/", "http://localhost@example.org/", "http://localhost:0/"])
def test_a_page_whose_address_names_no_whole_site_is_not_pictured(url: str) -> None:
    assert take_context(_page(url)) is None
