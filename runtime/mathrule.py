"""Arithmetic said aloud, worked out on this machine.

"cuánto es 27 por 43", "sumá 1234 más 5678", "open the calculator and multiply 12 by 5": the
numbers are in the sentence, so nobody has to be asked and nothing has to be looked at. The
words come from the language pack (data/lang/<code>.yaml: fast.math); this module knows no
language and no operating system.

    found = find("abrí la calculadora y sumá 1234 más 5678", pack_math, "es")
    found.prefix       -> "abrí la calculadora"      (parsed by the rules as any other clause)
    found.result       -> 6912
    found.typed        -> "1234+5678="               (what a calculator is given, key by key)
    found.said         -> "1234 más 5678 es 6912"    (what the user is told)
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction

from . import lang as L

# The decimal mark inside a typed expression. The executor swaps it for the system's own mark at
# the moment of typing (a calculator set to Spanish wants a comma whatever language was spoken).
DECIMAL = "\u2396"
_TOKEN = re.compile(r"\d+(?:[.,]\d+)*|\w+(?:['’]\w+)*|[+\-*/×÷=%]")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*$")
_SYMBOLS = {"+": "+", "-": "-", "*": "*", "/": "/", "×": "*", "÷": "/", "x": "*"}
MAX_TERMS = 8


@dataclass
class Found:
    prefix: str            # what was said before the arithmetic ("open the calculator"), may be empty
    terms: list            # [Fraction, op, Fraction, op, ...]
    in_app: bool           # the sentence asked for it "in the calculator"
    result: Fraction
    typed: str
    said: str


@dataclass
class _Rules:
    ask: list[tuple]
    in_app: list[tuple]
    verbs: dict[str, tuple[list[tuple], list[tuple]]]
    operations: dict[str, list[tuple]]
    articles: set[str]
    tails: list[tuple]
    percent_markers: list[tuple]
    percent_of: list[tuple]
    squares: list[tuple]
    names: dict
    say: str


def _phrases(items) -> list[tuple]:
    out = {tuple(L.fold(str(p)).split()) for p in items or []}
    return sorted((p for p in out if p), key=len, reverse=True)


def _starts(tok: list[str], i: int, phrases: Sequence[tuple]) -> int:
    for p in phrases:
        if tuple(tok[i:i + len(p)]) == p:
            return len(p)
    return 0


def _rules(cfg: dict) -> _Rules:
    percent = cfg.get("percent") or {}
    verbs = {op: (_phrases(v.get("say")), _phrases(v.get("join"))) for op, v in (cfg.get("verbs") or {}).items()}
    operations = {op: _phrases(words) for op, words in (cfg.get("ops") or {}).items()}
    return _Rules(
        ask=_phrases(cfg.get("ask")),
        in_app=_phrases(cfg.get("in_app")),
        verbs=verbs,
        operations=operations,
        articles={L.fold(str(word)) for word in cfg.get("articles") or []},
        tails=_phrases(cfg.get("tail")),
        percent_markers=_phrases(percent.get("markers")),
        percent_of=_phrases(percent.get("of")),
        squares=_phrases(cfg.get("squares")),
        names=cfg.get("names") or {},
        say=str(cfg.get("say") or "{expression} = {result}"),
    )


def number(text: str, decimal: str) -> Fraction | None:
    """A spoken number as written by the recogniser. `decimal` is the language's decimal mark;
    the other mark groups thousands when it is followed by exactly three digits."""
    other = "." if decimal == "," else ","
    parts = text.split(other)
    if len(parts) > 1:
        if all(len(p) == 3 and p.isdigit() for p in parts[1:-1]) and len(parts[-1].split(decimal)[0]) == 3:
            text = "".join(parts)
        elif len(parts) == 2 and decimal not in text:
            text = parts[0] + decimal + parts[1]          # "12.5" said in Spanish: the recogniser's habit
        else:
            return None
    if text.count(decimal) > 1:
        return None
    try:
        return Fraction(text.replace(decimal, "."))
    except (ValueError, ZeroDivisionError):
        return None


def compute(terms: list) -> Fraction | None:
    """Multiplication and division first, then the rest, left to right. None when it divides by zero."""
    values, ops = [terms[0]], []
    for i in range(1, len(terms), 2):
        op, v = terms[i], terms[i + 1]
        if op in "*/":
            if op == "/" and v == 0:
                return None
            values[-1] = values[-1] * v if op == "*" else values[-1] / v
        else:
            ops.append(op)
            values.append(v)
    total = values[0]
    for op, v in zip(ops, values[1:]):
        total = total + v if op == "+" else total - v
    return total


def show(value: Fraction, decimal: str) -> str:
    """A number as it is written for a person: whole when it is, else up to six decimals."""
    if value.denominator == 1:
        return str(value.numerator)
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")
    return text.replace(".", decimal)


def _percent_operand(tok: list[str], i: int, value: Fraction, rules: _Rules, decimal: str) -> tuple[list, int] | None:
    conjunction = _starts(tok, i, rules.percent_of)
    if not conjunction:
        return None
    base_index = i + conjunction
    if base_index >= len(tok) or not _NUMBER.match(tok[base_index]):
        return None
    base = number(tok[base_index], decimal)
    if base is None:
        return None
    return [value, "*", base, "/", Fraction(100)], base_index + 1


def _operand(tok: list[str], i: int, rules: _Rules, decimal: str) -> tuple[list, int] | None:
    if i >= len(tok) or not _NUMBER.match(tok[i]):
        return None
    value = number(tok[i], decimal)
    if value is None:
        return None
    i += 1
    square = _starts(tok, i, rules.squares)
    if square:
        return [value, "*", value], i + square
    percent = _starts(tok, i, rules.percent_markers)
    if percent:
        return _percent_operand(tok, i + percent, value, rules, decimal)
    return [value], i


def _plain_operand(tok: list[str], i: int, decimal: str) -> tuple[Fraction, int] | None:
    if i >= len(tok) or not _NUMBER.match(tok[i]):
        return None
    value = number(tok[i], decimal)
    return None if value is None else (value, i + 1)


def _operation(tok: list[str], i: int, rules: _Rules, only: str | None,
               join: Sequence[tuple]) -> tuple[str, int] | None:
    if only is not None:
        width = _starts(tok, i, join)
        if width:
            return only, width
        if i < len(tok) and tok[i] in _SYMBOLS and _SYMBOLS[tok[i]] == only and tok[i] != "x":
            return only, 1
        return None
    if i < len(tok) and tok[i] in _SYMBOLS:
        return _SYMBOLS[tok[i]], 1
    for op, words in rules.operations.items():
        width = _starts(tok, i, words)
        if width:
            return op, width
    return None


def _expression(tok: list[str], start: int, rules: _Rules, decimal: str,
                only: str | None = None, join: Sequence[tuple] = ()) -> tuple[list, int] | None:
    first = _operand(tok, start, rules, decimal)
    if first is None:
        return None
    terms, i = first
    while len(terms) < 2 * MAX_TERMS:
        found = _operation(tok, i, rules, only, join)
        if found is None:
            break
        op, width = found
        later = _plain_operand(tok, i + width, decimal)
        if later is None:
            break
        value, i = later
        terms += [op, value]
        only = None
    return (terms, i) if len(terms) >= 3 else None


def _finish(tok: list[str], i: int, rules: _Rules) -> bool | None:
    if i < len(tok) and tok[i] == "=":
        i += 1
    i += _starts(tok, i, rules.tails)
    app = _starts(tok, i, rules.in_app)
    if i + app != len(tok):
        return None
    return app > 0


def _match_expression(tok: list[str], start: int, rules: _Rules, decimal: str,
                      only: str | None = None, join: Sequence[tuple] = ()) -> tuple[list, bool] | None:
    parsed = _expression(tok, start, rules, decimal, only, join)
    if parsed is None:
        return None
    terms, i = parsed
    in_app = _finish(tok, i, rules)
    if in_app is None:
        return None
    return terms, in_app


def _ends_with(tok: list[str], end: int, phrases: Sequence[tuple]) -> bool:
    for phrase in phrases:
        if len(phrase) <= end and tuple(tok[end - len(phrase):end]) == phrase:
            return True
    return False


def _is_stated_result(tok: list[str], start: int, rules: _Rules) -> bool:
    if start == 0:
        return False
    return tok[start - 1] == "=" or _ends_with(tok, start, rules.tails)


def _match_at(tok: list[str], start: int, rules: _Rules, decimal: str) -> tuple[tuple[list, bool] | None, bool]:
    for op, (say, join) in rules.verbs.items():
        width = _starts(tok, start, say)
        if width:
            return _match_expression(tok, start + width, rules, decimal, op, join), True
    ask = _starts(tok, start, rules.ask)
    if ask:
        after = start + ask
        while after < len(tok) and tok[after] in rules.articles:
            after += 1
        return _match_expression(tok, after, rules, decimal), False
    return _match_expression(tok, start, rules, decimal), False


def find(text: str, cfg: dict | None, decimal: str = ".") -> Found | None:
    """The arithmetic a sentence ends in, or None. Everything from some word to the end has to be
    the calculation (an asking word, numbers joined by operations, "in the calculator"); what
    comes before it is returned for the rules to parse."""
    if not cfg or not any(ch.isdigit() for ch in text):
        return None
    rules = _rules(cfg)
    found = list(_TOKEN.finditer(text))
    tok = [L.fold(m.group(0)) for m in found]
    for start in range(len(tok)):
        match, is_verb = _match_at(tok, start, rules, decimal)
        if match is None:
            if is_verb:
                return None
            continue
        if _is_stated_result(tok, start, rules):
            return None
        terms, in_app = match
        result = compute(terms)
        if result is None:
            return None
        spoken = " ".join(show(t, decimal) if isinstance(t, Fraction) else str(rules.names.get(t, t))
                          for t in terms)
        typed = "".join(show(t, DECIMAL) if isinstance(t, Fraction) else t for t in terms) + "="
        said = rules.say.format(expression=spoken, result=show(result, decimal))
        return Found(prefix=text[:found[start].start()], terms=terms, in_app=in_app,
                     result=result, typed=typed, said=said)
    return None
