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
from dataclasses import dataclass
from fractions import Fraction

from . import lang as L

# The decimal mark inside a typed expression. The executor swaps it for the system's own mark at
# the moment of typing (a calculator set to Spanish wants a comma whatever language was spoken).
DECIMAL = "\u2396"
_TOKEN = re.compile(r"\d+(?:[.,]\d+)*|\w+|[+\-*/×÷=]")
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


def _phrases(items) -> list[tuple]:
    out = {tuple(L.fold(str(p)).split()) for p in items or []}
    return sorted((p for p in out if p), key=len, reverse=True)


def _starts(tok: list[str], i: int, phrases) -> int:
    for p in phrases:
        if tuple(tok[i:i + len(p)]) == p:
            return len(p)
    return 0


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


def find(text: str, cfg: dict | None, decimal: str = ".") -> Found | None:
    """The arithmetic a sentence ends in, or None. Everything from some word to the end has to be
    the calculation (an asking word, numbers joined by operations, "in the calculator"); what
    comes before it is returned for the rules to parse."""
    if not cfg or not any(ch.isdigit() for ch in text):
        return None
    found = list(_TOKEN.finditer(text))
    tok = [L.fold(m.group(0)) for m in found]
    ask, in_app = _phrases(cfg.get("ask")), _phrases(cfg.get("in_app"))
    ops = {op: _phrases(words) for op, words in (cfg.get("ops") or {}).items()}
    verbs = {op: (_phrases(v.get("say")), _phrases(v.get("join"))) for op, v in (cfg.get("verbs") or {}).items()}

    def operation(i: int, only: str | None = None, join=()) -> tuple[str, int] | None:
        if only is not None:
            n = _starts(tok, i, join)
            if n:
                return only, n
        if i < len(tok) and tok[i] in _SYMBOLS and (tok[i] != "x" or only is None):
            return _SYMBOLS[tok[i]], 1
        for op, words in ops.items():
            n = _starts(tok, i, words)
            if n:
                return op, n
        return None

    def expression(i: int, only: str | None = None, join=()) -> tuple[list, int] | None:
        if i >= len(tok) or not _NUMBER.match(tok[i]):
            return None
        first = number(tok[i], decimal)
        if first is None:
            return None
        terms, i = [first], i + 1
        while len(terms) < 2 * MAX_TERMS:
            got = operation(i, only, join)
            if got is None or i + got[1] >= len(tok) or not _NUMBER.match(tok[i + got[1]]):
                break
            value = number(tok[i + got[1]], decimal)
            if value is None:
                return None
            terms += [got[0], value]
            i += got[1] + 1
        return (terms, i) if len(terms) >= 3 else None

    for start in range(len(tok)):
        i, got = start, None
        n = _starts(tok, i, ask)
        for op, (say, join) in verbs.items():
            v = _starts(tok, i, say)
            if v:
                got = expression(i + v, op, join)
                break
        else:
            got = expression(i + n)
            if got is None and n == 0 and start > 0:
                continue
        if got is None:
            continue
        terms, i = got
        if i < len(tok) and tok[i] == "=":
            i += 1
        app = _starts(tok, i, in_app)
        if i + app != len(tok):
            continue
        result = compute(terms)
        if result is None:
            return None
        names = cfg.get("names") or {}
        spoken = " ".join(show(t, decimal) if isinstance(t, Fraction) else str(names.get(t, t)) for t in terms)
        typed = "".join(show(t, DECIMAL) if isinstance(t, Fraction) else t for t in terms) + "="
        said = str(cfg.get("say") or "{expression} = {result}").format(expression=spoken, result=show(result, decimal))
        return Found(prefix=text[:found[start].start()], terms=terms, in_app=bool(app), result=result, typed=typed, said=said)
    return None
