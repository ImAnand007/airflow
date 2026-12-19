from __future__ import annotations

import argparse
import os
import sys

if not __package__:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from runtime import lessons, lessonsstore

USAGE = """\
on | off                      turn lessons on or off (kept in the settings file)
list                          the lessons kept, oldest first
forget ID                     drop one
clear                         drop every lesson
export tasks.yaml [--check]   write the benchmark task file (offline)

The agent records a lesson only while lessons are on (runtime/lessons.py). This tool never
collects anything: it reads, deletes and exports what is already kept, and every task it writes
comes from the synthetic templates of data/lessons.yaml. Nothing leaves the Mac.
"""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m tools.lessons",
                                     description="Turn local failures into regression tasks, by hand and offline.",
                                     epilog=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", help="the lessons file (default: FREEFALL_LESSONS_FILE or Freefall's folder)")
    parser.add_argument("--settings", help="the settings file the on/off choice is kept in")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("on", help="turn lessons on")
    commands.add_parser("off", help="turn lessons off")
    commands.add_parser("list", help="the lessons kept")
    forget = commands.add_parser("forget", help="drop one lesson")
    forget.add_argument("lesson_id")
    commands.add_parser("clear", help="drop every lesson")
    export = commands.add_parser("export", help="write the benchmark task file")
    export.add_argument("out")
    export.add_argument("--check", action="store_true", help="validate the file with benchmark.tasks")

    return parser


def _store(args: argparse.Namespace) -> lessonsstore.LessonStore:
    return lessonsstore.LessonStore(args.file)


def _listing(store: lessonsstore.LessonStore, is_on: bool) -> str:
    entries = store.items()
    lines = [f"lessons: {'on' if is_on else 'off'}"]
    lines += [f"{lesson.id}  {lesson.code}  {lesson.lang}  {lesson.made}" for lesson in entries]
    lines.append(f"{len(entries)} lesson(s)")

    return "\n".join(lines)


def main(argv=None) -> int:
    args = _parser().parse_args(argv)

    if args.command in ("on", "off"):
        lessons.choose(args.command == "on", args.settings)
        print(f"lessons {args.command}")
        return 0
    if args.command == "list":
        print(_listing(_store(args), lessons.enabled(path=args.settings)))
        return 0
    if args.command == "forget":
        print("dropped" if _store(args).forget(args.lesson_id) else "no such lesson")
        return 0
    if args.command == "clear":
        print(f"dropped {_store(args).clear()} lesson(s)")
        return 0

    return _export(args)


def _export(args: argparse.Namespace) -> int:
    count = _store(args).export(args.out)
    print(f"wrote {count} lesson task(s) to {args.out}")
    if args.check:
        from benchmark import tasks as benchmark_tasks
        benchmark_tasks.load(args.out)
        print("the file is a valid benchmark task file")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
