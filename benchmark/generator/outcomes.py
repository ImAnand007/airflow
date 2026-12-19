from __future__ import annotations

import re
from collections.abc import Callable
from urllib.parse import quote

from benchmark.generator.schema import Goal

_PRESS = r"^(press|open) #\d+$"
_TYPE = r'^type (#\d+ )?"[^"]*"$'
_SLIDER_ACTION = r"^(drag|key) "
_SLIDER_TOLERANCE = 3
_SLIDER_TOP = 100
_SLIDER_LEAD = 37


def fixture_query(goal_id: str, variation: dict[str, str], page_seed: int) -> str:
    """The query the local fixture needs for this goal and variation."""
    if goal_id == "slider":
        value = int(variation["value"])
        start = (value + _SLIDER_LEAD) % (_SLIDER_TOP + 1)
        return f"seed={page_seed}&start={start}&want={value}"

    return f"seed={page_seed}"


def outcome_checks(goal: Goal, variation: dict[str, str]) -> list[dict[str, object]]:
    """The checks that say the fixture ended in the requested state."""
    checks = _BUILDERS[goal.id](variation)
    for field, label in goal.status_labels.items():
        checks.append({"page_text_contains": f"{label}: {variation[field]}"})

    return checks


def _menu(variation: dict[str, str]) -> list[dict[str, object]]:
    menu, item = variation["menu"], variation["item"]
    return [
        {"url_contains": f"#menu={_encoded(menu)}&chose={_encoded(item)}"},
        {"action_matches": _PRESS},
    ]


def _tabs(variation: dict[str, str]) -> list[dict[str, object]]:
    tab, fact = variation["tab"], variation["fact"]
    return [
        {"url_contains": f"#tab={_encoded(tab)}"},
        {"page_text_contains": fact},
        {"answer_contains": fact},
    ]


def _selection(variation: dict[str, str]) -> list[dict[str, object]]:
    label, value = variation["label"], variation["value"]
    return [
        {"url_contains": f"#row={_encoded(label)}"},
        {"answer_matches": rf"\b{re.escape(value)}\b"},
        {"action_matches": _PRESS},
    ]


def _slider(variation: dict[str, str]) -> list[dict[str, object]]:
    value = int(variation["value"])
    low = max(0, value - _SLIDER_TOLERANCE)
    high = min(_SLIDER_TOP, value + _SLIDER_TOLERANCE)
    return [
        {"url_matches": f"#value=({_alternatives(low, high)})$"},
        {"action_matches": _SLIDER_ACTION},
    ]


def _form(variation: dict[str, str]) -> list[dict[str, object]]:
    name, email = variation["name"], variation["email"]
    fragment = f"#name={_encoded(name)}&email={_encoded(email)}"

    return [
        {"url_matches": re.escape(fragment) + r"\Z"},
        {"action_matches": _TYPE},
    ]


def _counter(variation: dict[str, str]) -> list[dict[str, object]]:
    count = variation["count"]
    return [
        {"url_matches": rf"#count={re.escape(count)}\Z"},
        {"answer_matches": rf"\b{re.escape(count)}\b"},
        {"action_matches": _PRESS},
        {"steps_at_most": max(12, int(count) * 6)},
    ]


def _encoded(value: str) -> str:
    return quote(value, safe="")


def _alternatives(low: int, high: int) -> str:
    return "|".join(str(number) for number in range(low, high + 1))


_BUILDERS: dict[str, Callable[[dict[str, str]], list[dict[str, object]]]] = {
    "menu": _menu,
    "tabs": _tabs,
    "selection": _selection,
    "slider": _slider,
    "form": _form,
    "counter": _counter,
}
