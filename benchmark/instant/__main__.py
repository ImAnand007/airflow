from __future__ import annotations

import argparse
from collections.abc import Sequence

from benchmark.instant.cases import LANGUAGES, PARTS, load, path
from benchmark.instant.replay import replay
from benchmark.instant.report import failures, table


def main(argv: Sequence[str] | None = None) -> int:
    """Print what the local rules do with the everyday commands, over made-up screens."""
    parser = argparse.ArgumentParser(prog="python -m benchmark.instant", description=main.__doc__)
    parser.add_argument("--part", choices=PARTS, action="append", help="only this part of the list")
    parser.add_argument("--language", choices=LANGUAGES, action="append", help="only this language")
    parser.add_argument("--failures", action="store_true", help="also list what a model was asked or went wrong")
    options = parser.parse_args(argv)
    outcomes = {f"{part} {language}": replay(load(part, [language])) for part in options.part or PARTS
                for language in options.language or LANGUAGES if path(part, language).exists()}
    print(table(outcomes))
    if options.failures:
        print("\n".join(["", *(failures(some) for some in outcomes.values())]))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
