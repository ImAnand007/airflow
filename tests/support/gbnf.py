from __future__ import annotations

import re

TOKEN = re.compile(r'\s+|"(?:[^"\\]|\\.)*"|\[(?:[^\]\\]|\\.)*\]|[a-z]+|\{\d+(?:,\d*)?\}|[()|*+?]')
ESCAPED = re.compile(r"\\(.)")
CONTROLS = {"n": "\n", "r": "\r", "t": "\t"}


def compiled(grammar: str) -> re.Pattern[str]:
    """A grammar with no rule that names itself, as the expression that matches the same texts.

    Raises:
        ValueError: The grammar has something this reader does not know, or a rule that is missing.
    """
    rules = dict(line.split(" ::= ", 1) for line in grammar.splitlines())

    return re.compile(_expression(rules, "root"))


def _expression(rules: dict[str, str], name: str) -> str:
    if name not in rules:
        raise ValueError(f"no rule {name}")

    body, end, written = rules[name], 0, []
    for token in TOKEN.finditer(body):
        if token.start() != end:
            break
        end = token.end()
        written.append(_piece(rules, token[0]))

    if end != len(body):
        raise ValueError(f"cannot read {name} from {body[end:end + 20]!r}")

    return "(?:" + "".join(written) + ")"


def _piece(rules: dict[str, str], token: str) -> str:
    if token.isspace():
        return ""
    if token.startswith('"'):
        text = ESCAPED.sub(lambda found: CONTROLS.get(found[1], found[1]), token[1:-1])
        return "(?:" + re.escape(text) + ")"
    if token.isalpha():
        return _expression(rules, token)

    return token
