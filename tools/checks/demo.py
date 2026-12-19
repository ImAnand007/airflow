from __future__ import annotations

import argparse
from collections.abc import Sequence

from benchmark.challenges.desktop import fixtures
from runtime.actions import ParseError, parse_line
from runtime.fast import READY, Router, Step
from runtime.lang import fold

LANGUAGES = ("en", "es")
FIXTURE_ROOT = "/fixture"
FIXTURE_FOLDERS_PREFIX = f"{FIXTURE_ROOT}/folders/"
FIXTURE_BROWSER = "safari"
SIMULATED_LABEL = "simulated outcome (offline fixture router, nothing was executed)"
PLANNER_FALLBACK_PREFIX = "planner fallback: "


def _fixture_apps(language: str) -> dict[str, str]:
    """Map folded fixture application names to fictional bundle paths."""
    catalogue = fixtures()
    apps = {fold(str(name)): f"{FIXTURE_ROOT}/{name}.app" for name in catalogue["apps"]}
    localized = catalogue[language]["apps"]
    apps.update({fold(str(label)): f"{FIXTURE_ROOT}/{name}.app" for label, name in localized.items()})

    return apps


def _resolve_no_fixture_app(name: str, cutoff: float = 0.0, prefix: bool = True) -> tuple[str, str] | None:
    """Return no fuzzy app match, keeping every fixture path explicit."""
    return None


def _is_fixture_folder(path: str) -> bool:
    """Report whether a path belongs to the fictional fixture folders."""
    return path.startswith(FIXTURE_FOLDERS_PREFIX)


def _replace_folders_with_fixtures(rules: Router, language: str) -> None:
    """Point one language pack's folder names at fictional paths."""
    pack = rules.pack(language)
    pack.folders = {name: f"{FIXTURE_FOLDERS_PREFIX}{name}" for name in pack.folders}


def build_router(language: str) -> Router:
    """Return a router backed only by fixture browser, applications and folders.

    Args:
        language: Language code of the command, en or es.

    Returns:
        A local router with every operating system lookup replaced by a fake.
    """
    if language not in LANGUAGES:
        raise ValueError(f"unsupported language: {language}")

    apps = _fixture_apps(language)
    rules = Router(
        apps_index=lambda: apps,
        apps_resolve=_resolve_no_fixture_app,
        is_folder=_is_fixture_folder,
    )
    _replace_folders_with_fixtures(rules, language)
    rules.browser_path = lambda: apps[FIXTURE_BROWSER]

    return rules


def _action_lines(step: Step) -> tuple[str, ...]:
    """Return validated action lines for a ready step, or an empty tuple for fallback."""
    if step.status != READY:
        return ()

    raw_lines = step.recipe or ((step.line,) if step.line else ())
    actions: list[str] = []
    for raw_line in raw_lines:
        try:
            action = parse_line(raw_line)
        except ParseError:
            return ()
        if action is None:
            return ()
        actions.append(action.line())

    return tuple(actions)


def _outcome_lines(language: str, command: str) -> list[str]:
    """Return simulated output lines for one command without executing anything."""
    rules = build_router(language)
    steps = rules.parse(command, language, final=True)
    lines = [SIMULATED_LABEL]
    for step in steps:
        actions = _action_lines(step)
        if actions:
            lines.extend(actions)
            continue
        lines.append(f"{PLANNER_FALLBACK_PREFIX}{step.text}")

    if not steps:
        lines.append(f"{PLANNER_FALLBACK_PREFIX}{command}")

    return lines


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m tools.checks.demo",
        description="Show a simulated offline routing outcome for one text command.",
    )
    parser.add_argument("--lang", required=True, choices=LANGUAGES, help="command language")
    parser.add_argument("command", help="one text command to route offline")
    arguments = parser.parse_args(argv)
    if not arguments.command.strip():
        parser.error("command must not be empty")

    return arguments


def main(argv: Sequence[str] | None = None) -> int:
    """Print the simulated local router outcome for one command.

    Args:
        argv: Command line arguments, defaulting to sys.argv.

    Returns:
        Process exit code.
    """
    arguments = _parse_arguments(argv)
    lines = _outcome_lines(arguments.lang, arguments.command.strip())
    print("\n".join(lines))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
