import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from benchmark.pages.catalog import LANGUAGES, catalog
from benchmark.pages.schema import Attempt, Task
from benchmark.pages.scoring import parse_title, read_attempts, render_table, write_attempt
from benchmark.pages.server import DEFAULT_PORT, HOST, make_server


def main(arguments: Sequence[str] | None = None) -> int:
    """Serve the pages, list their tasks, or record and compare what agents did with them."""
    options = _parser().parse_args(arguments)

    try:
        return options.run(options)
    except (OSError, ValueError) as error:
        raise SystemExit(f"benchmark.pages: {error}") from error


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m benchmark.pages")
    commands = parser.add_subparsers(required=True)

    serve = commands.add_parser("serve", help="serve the pages to this computer only")
    serve.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve.set_defaults(run=_serve)

    listing = commands.add_parser("list", help="show each task, its address and what to ask for")
    listing.add_argument("--lang", choices=LANGUAGES, default="en")
    listing.add_argument("--port", type=int, default=DEFAULT_PORT)
    listing.add_argument("--json", action="store_true", help="one JSON object per line, for another program")
    listing.set_defaults(run=_list)

    record = commands.add_parser("record", help="add the title of a finished page to a results file")
    record.add_argument("file", type=Path)
    record.add_argument("--agent", required=True)
    record.add_argument("--task", required=True, choices=[task.id for task in catalog()], metavar="TASK")
    record.add_argument("--lang", choices=LANGUAGES, default="en")
    record.add_argument("--title", required=True, help="the title of the window when the agent ended")
    record.set_defaults(run=_record)

    score = commands.add_parser("score", help="compare the agents of a results file")
    score.add_argument("file", type=Path)
    score.set_defaults(run=_score)

    return parser


def _serve(options: argparse.Namespace) -> int:
    with make_server(options.port) as server:
        print(f"http://{HOST}:{server.server_port}/  (stop with control C)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("stopped")

    return 0


def _list(options: argparse.Namespace) -> int:
    for task in catalog():
        address = f"http://{HOST}:{options.port}/{task.path(options.lang)}"
        print(_as_json(task, address, options.lang) if options.json else _as_text(task, address, options.lang))

    return 0


def _as_json(task: Task, address: str, language: str) -> str:
    return json.dumps({"id": task.id, "kind": task.kind, "address": address, "request": task.requests[language],
                       "success": sorted(task.success), "limit_in_seconds": task.limit_in_seconds}, ensure_ascii=False)


def _as_text(task: Task, address: str, language: str) -> str:
    success = " or ".join(sorted(task.success))
    return (f"{task.id}  [{task.kind}, {success} within {task.limit_in_seconds} s]\n"
            f"  {address}\n  {task.requests[language]}")


def _record(options: argparse.Namespace) -> int:
    reading = parse_title(options.title)
    write_attempt(options.file, Attempt(agent=options.agent, task=options.task, language=options.lang,
                                        state=reading.state, moves=reading.moves, seconds=reading.seconds))
    return 0


def _score(options: argparse.Namespace) -> int:
    print(render_table(read_attempts(options.file), catalog()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
