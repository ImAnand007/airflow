from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

FENCE_PATTERN = re.compile(r"^ {0,3}(`{3,}|~{3,})")
INLINE_CODE_PATTERN = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")
LINK_PATTERN = re.compile(r"!?\[[^\]\n]*\]\(\s*(?:<([^>\n]+)>|([^)\s]+))(?:\s+[\"'][^\"'\n]*[\"'])?\s*\)")
EXTERNAL_SCHEME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
MISSING_TARGET = "missing target"
ESCAPES_REPOSITORY = "path escapes repository"


@dataclass(frozen=True)
class BrokenLink:
    source: str
    line_number: int
    target: str
    reason: str

    def describe(self) -> str:
        """Format the broken link for terminal output."""
        return f"{self.source}:{self.line_number}: {self.target}: {self.reason}"


def is_closing_fence(line: str, character: str, minimum_length: int) -> bool:
    """Return whether a line closes the current fenced code block."""
    match = FENCE_PATTERN.match(line)
    if match is None:
        return False

    run = match.group(1)
    trailing = line[match.end():]
    return run[0] == character and len(run) >= minimum_length and trailing.strip() == ""


def visible_lines(markdown: str) -> Iterator[tuple[int, str]]:
    """Yield numbered Markdown lines outside fenced code blocks."""
    fence_character = ""
    fence_length = 0
    for line_number, line in enumerate(markdown.splitlines(), start=1):
        is_inside_fence = bool(fence_character)
        if is_inside_fence and is_closing_fence(line, fence_character, fence_length):
            fence_character = ""
            continue
        if is_inside_fence:
            continue

        opening = FENCE_PATTERN.match(line)
        if opening:
            fence_character = opening.group(1)[0]
            fence_length = len(opening.group(1))
            continue

        yield line_number, line


def remove_inline_code(line: str) -> str:
    """Replace Markdown inline code spans with spaces."""
    return INLINE_CODE_PATTERN.sub(" ", line)


def find_targets(line: str) -> list[str]:
    """Extract inline link and image destinations from one line."""
    return [
        angle_destination or plain_destination
        for angle_destination, plain_destination in LINK_PATTERN.findall(line)
        if angle_destination or plain_destination
    ]


def is_external(target: str) -> bool:
    """Return whether the target points outside the repository by URL."""
    if target.startswith("//"):
        return True

    return EXTERNAL_SCHEME_PATTERN.match(target) is not None


def local_target_path(target: str) -> str | None:
    """Return the local file portion of a target, or None to skip it."""
    stripped = target.strip()
    if not stripped or stripped.startswith("#") or is_external(stripped):
        return None

    path_part = stripped.split("#", 1)[0].split("?", 1)[0]
    if not path_part:
        return None

    return unquote(path_part)


def check_target(root: Path, markdown_file: Path, target: str) -> str | None:
    """Return why a local target is unusable, or None when it resolves."""
    local_path = local_target_path(target)
    if local_path is None:
        return None
    if Path(local_path).is_absolute():
        return ESCAPES_REPOSITORY

    root_path = root.resolve()
    candidate = (markdown_file.resolve().parent / local_path).resolve()
    if not candidate.is_relative_to(root_path):
        return ESCAPES_REPOSITORY
    if not candidate.exists():
        return MISSING_TARGET

    return None


def check_line(root: Path, markdown_file: Path, numbered_line: tuple[int, str]) -> list[BrokenLink]:
    """Check every Markdown link on one numbered line."""
    line_number, line = numbered_line
    source = markdown_file.relative_to(root).as_posix()
    broken: list[BrokenLink] = []
    for target in find_targets(remove_inline_code(line)):
        reason = check_target(root, markdown_file, target)
        if reason is None:
            continue

        broken.append(BrokenLink(source, line_number, target, reason))

    return broken


def check_file(root: Path, markdown_file: Path) -> list[BrokenLink]:
    """Check every local Markdown link in one file."""
    markdown = markdown_file.read_text(encoding="utf-8")
    broken: list[BrokenLink] = []
    for numbered_line in visible_lines(markdown):
        broken.extend(check_line(root, markdown_file, numbered_line))

    return broken


def find_markdown_files(root: Path) -> list[Path]:
    """List README.md and documentation Markdown files in stable order."""
    markdown_files: list[Path] = []
    readme = root / "README.md"
    if readme.is_file():
        markdown_files.append(readme)

    documentation = root / "documentation"
    if documentation.is_dir():
        markdown_files.extend(
            path for path in sorted(documentation.glob("**/*.md")) if path.is_file()
        )

    return markdown_files


def check_repository(root: Path) -> list[BrokenLink]:
    """Check every local Markdown link under the repository root.

    Args:
        root: Repository root containing README.md and documentation.

    Returns:
        Broken links in file and line order.
    """
    root_path = root.resolve()
    broken: list[BrokenLink] = []
    for markdown_file in find_markdown_files(root_path):
        broken.extend(check_file(root_path, markdown_file))

    return broken


def parse_arguments(argv: list[str] | None) -> argparse.Namespace:
    """Parse command line arguments for the link check."""
    parser = argparse.ArgumentParser(
        description="Check local Markdown links in README.md and documentation."
    )
    parser.add_argument(
        "root",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="repository root to check",
    )

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the local Markdown link check.

    Args:
        argv: Command line arguments, defaulting to sys.argv.

    Returns:
        Process exit code: zero when every link resolves, one otherwise.
    """
    arguments = parse_arguments(argv)
    root = arguments.root.resolve()
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 2

    broken_links = check_repository(root)
    for broken_link in broken_links:
        print(broken_link.describe())

    return 1 if broken_links else 0


if __name__ == "__main__":
    raise SystemExit(main())
