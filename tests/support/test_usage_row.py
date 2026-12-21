from __future__ import annotations

from types import SimpleNamespace

from runtime.intelligence.catalog import THINKING
from runtime.usage_log import usage_row


def test_the_usage_row_carries_the_same_counts_as_the_report() -> None:
    call = SimpleNamespace(provider="vendor", model="model", effective_route="default", has_picture=False,
                           prompt_tokens=11, cached_tokens=9, completion_tokens=2, cost_usd=0.01,
                           ms_first_token=1.0, ms_first_line=2.0, ms_total=3.0, elements_sent=4,
                           elements_dropped=3, picture_omitted=False, cut=True, route=THINKING)

    row = usage_row(call, "en", True)

    assert row["cached_tokens"] == 9
    assert row["elements_sent"] == 4
    assert row["elements_dropped"] == 3
    assert row["picture_omitted"] is False
    assert row["cut"] is True
    assert row["tier"] == THINKING


def test_a_call_without_the_new_attributes_defaults_to_neutral_values() -> None:
    call = SimpleNamespace(provider="vendor", model="model", effective_route="default", has_picture=False,
                           prompt_tokens=1, cached_tokens=0, completion_tokens=2, cost_usd=None,
                           ms_first_token=None, ms_first_line=None, ms_total=0.0)

    row = usage_row(call, "en", False)

    assert row["elements_sent"] == 0
    assert row["elements_dropped"] == 0
    assert row["picture_omitted"] is False
    assert row["cut"] is False
    assert row["tier"] == ""
