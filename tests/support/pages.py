import json
from collections.abc import Callable
from pathlib import Path

from benchmark.pages.catalog import FOLDER, LANGUAGES, catalog, page_names

type Evaluate = Callable[[str], object]

HARNESS = Path(__file__).parent.parent / "benchmarks" / "pages"
HARNESS_FILES = ("dom.js", "hands.js", "games.js", "software.js", "check.js")


def script_of(page: str) -> str:
    """The script of one page, without its markup."""
    text = (FOLDER / f"{page}.html").read_text(encoding="utf-8")
    return text.partition("<script>")[2].partition("</script>")[0]


def harness(expression: str) -> str:
    """A program that loads the fake browser, the solvers and the pages, and prints one value.

    Args:
        expression: JavaScript that may use SCRIPTS and TASKS.

    Returns:
        The source to run.
    """
    sources = [(HARNESS / name).read_text(encoding="utf-8") for name in HARNESS_FILES]
    tasks = [{"id": task.id, "page": task.page, "parameters": dict(task.parameters), "language": language,
              "search": "?" + task.path(language).partition("?")[2]} for task in catalog() for language in LANGUAGES]
    scripts = {page: script_of(page) for page in page_names()}

    return "\n".join([*sources, f"const SCRIPTS = {json.dumps(scripts)};", f"const TASKS = {json.dumps(tasks)};",
                      f"report({expression});"])
