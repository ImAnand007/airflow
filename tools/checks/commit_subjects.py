from __future__ import annotations

import re
import sys
from typing import TextIO

ALLOWED_TYPES = (
    "build",
    "chore",
    "ci",
    "docs",
    "feat",
    "fix",
    "perf",
    "refactor",
    "revert",
    "style",
    "test",
)
MAXIMUM_SUBJECT_CHARACTERS = 256
EM_DASH = "\u2014"
EXPECTED_FORMAT = "type(scope): summary"
SUBJECT_PATTERN = re.compile(
    r"^(?P<type>[a-z]+)"
    r"(?:\((?P<scope>[a-z0-9]+(?:[._/-][a-z0-9]+)*)\))?"
    r"(?P<breaking>!)?: (?P<summary>\S(?:.*\S)?)$"
)


def strip_trailing_line_ending(subject: str) -> str:
    """Remove one trailing LF or CRLF line ending from a subject."""
    if subject.endswith("\r\n"):
        return subject[:-2]
    if subject.endswith(("\n", "\r")):
        return subject[:-1]

    return subject


def read_subject(stream: TextIO) -> str:
    """Read one bounded subject candidate from a text stream."""
    raw_subject = stream.read(MAXIMUM_SUBJECT_CHARACTERS + 3)
    return strip_trailing_line_ending(raw_subject)


def find_subject_problem(subject: str) -> str | None:
    """Return why a subject is not conventional, or None when it is valid."""
    if not subject.strip():
        return "subject is empty"
    if len(subject) > MAXIMUM_SUBJECT_CHARACTERS:
        return f"subject exceeds {MAXIMUM_SUBJECT_CHARACTERS} characters"
    if any(not character.isprintable() for character in subject):
        return "subject must be one printable line"
    if EM_DASH in subject:
        return "subject must not contain an em dash"

    match = SUBJECT_PATTERN.fullmatch(subject)
    if match is None:
        return f"subject must match {EXPECTED_FORMAT}"

    subject_type = match.group("type")
    if subject_type not in ALLOWED_TYPES:
        return f"type must be one of: {', '.join(ALLOWED_TYPES)}"

    return None


def run(subject_stream: TextIO, error_stream: TextIO) -> int:
    """Check one subject from a stream and return the process exit code."""
    subject = read_subject(subject_stream)
    problem = find_subject_problem(subject)
    if problem is None:
        return 0

    print(problem, file=error_stream)
    return 1


def main() -> int:
    """Check the pull request title supplied on standard input."""
    return run(sys.stdin, sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
