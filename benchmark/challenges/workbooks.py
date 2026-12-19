import re
from dataclasses import dataclass
from typing import NamedTuple

from .sheets import Answer, Workbook


class Rule(NamedTuple):
    order: int
    total: int
    count: int


@dataclass(frozen=True)
class Row:
    key: str
    first: int
    second: int

    def metric(self, order: int) -> int:
        """Rank by change, distance, joint size or worst case."""
        change = self.second - self.first
        size = self.first + self.second

        return (change, -change, abs(change), -abs(change), size, -size,
                min(self.first, self.second), -max(self.first, self.second))[order]


def _answer(rows: list[Row], rule: Rule) -> Answer:
    ranked = sorted(rows, key=lambda row: (-row.metric(rule.order), row.key))
    selected = ranked[:rule.count]
    amounts = ((r.first, r.second, abs(r.first - r.second))[rule.total] for r in selected)

    return ",".join(r.key for r in selected), str(sum(amounts))


def _rule(raw: object) -> Rule:
    if not isinstance(raw, list) or len(raw) != 3 or not all(type(x) is int for x in raw):
        raise ValueError("invalid sheet rule")

    rule = Rule(*raw)
    if rule.order not in range(8) or rule.total not in range(3) or rule.count not in (2, 3):
        raise ValueError("unsupported sheet rule")

    return rule


def _number(value: object) -> int:
    if type(value) is not int or not 1 <= value <= 100:
        raise ValueError("invalid sheet value")

    return value


def _rows(values: object) -> list[Row]:
    if not isinstance(values, dict) or len(values) != 5:
        raise ValueError("expected five keyed rows")

    rows = []
    for key, pair in values.items():
        if not re.fullmatch("[A-Z]{2}", key) or not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("invalid row")

        rows.append(Row(key, _number(pair[0]), _number(pair[1])))

    return rows


def _correct(rows: list[Row], correction: object) -> list[Row]:
    if not isinstance(correction, list) or len(correction) != 2:
        raise ValueError("invalid correction")

    key, value = correction
    if key not in {row.key for row in rows}:
        raise ValueError("unknown corrected row")

    return [Row(r.key, r.first, _number(value)) if r.key == key else r for r in reversed(rows)]


def workbook(case: dict, language: str, words: dict) -> Workbook:
    """Cross-check both fixture answers against independent row calculations."""
    rule = _rule(case["rule"])
    rows = _rows(case["values"])
    revised = _correct(rows, case["correction"])
    draft, final = _answer(rows, rule), _answer(revised, rule)
    if draft != tuple(case["draft"]) or final != tuple(case["final"]) or draft == final:
        raise ValueError("incorrect or unchanged sheet answer")

    project, first, second, opening = case[language]
    suffix = words["request"].format(count=rule.count, order=words["order"][rule.order],
                                     total=words["total"][rule.total])
    labels = (f"A: {first}", f"B: {second}", *words["labels"])

    return Workbook(project, f"{opening} {suffix}", labels, tuple(f"{r.key}: {r.first}" for r in rows),
                    tuple(f"{r.key}: {r.second}" for r in rows[1:] + rows[:1]),
                    tuple(f"{r.key}: {r.second}" for r in revised), words["changed"], words["noise"], draft, final)
