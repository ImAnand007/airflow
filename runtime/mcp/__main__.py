from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from . import wire
from .enums import Mode
from .facade import ServiceFacade
from .server import Server
from .tools import build_tools

DESCRIPTION = "Serve Freefall over the Model Context Protocol on standard input and output."


def parse_arguments(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse the command line options."""
    parser = argparse.ArgumentParser(prog="python -m runtime.mcp", description=DESCRIPTION)
    parser.add_argument("--live", action="store_true",
                        help="let the tools act on this Mac; without it the server only observes")
    parser.add_argument("--lang", default="auto", help="language code of a pack in data/lang, or auto")
    parser.add_argument("--brain", default=None, help="mlx (the local selector), openrouter or local")
    return parser.parse_args(argv)


def _service(arguments: argparse.Namespace) -> object:
    from ..service import Service
    return Service(lang=arguments.lang, brain=arguments.brain, dry_run=not arguments.live,
                   overlay=False, trigger=False)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the MCP server on standard input and output, dry-run unless --live."""
    from ..server import reserve_stdout

    arguments = parse_arguments(argv)
    records = reserve_stdout()
    mode = Mode.ACT if arguments.live else Mode.DRY_RUN
    facade = ServiceFacade(_service(arguments), mode=mode)
    return Server(build_tools(facade), wire.utf8_lines(sys.stdin), records, error_writer=sys.stderr).serve()


if __name__ == "__main__":
    raise SystemExit(main())
