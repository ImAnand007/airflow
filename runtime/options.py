from __future__ import annotations

import argparse

from . import lang

AUTOMATIC = "auto"


def check(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> None:
    """End with a usage error for a language with no pack and for a typed command with no words."""
    known = [AUTOMATIC, *lang.available()]
    if arguments.lang not in known:
        parser.error(f"argument --lang: unknown language {arguments.lang!r}; one of {', '.join(known)}")

    if arguments.text is not None and not arguments.text.strip():
        parser.error("argument --text: the command is empty")
