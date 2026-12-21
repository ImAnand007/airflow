from __future__ import annotations

from dataclasses import dataclass

from ..actions import ParseError, parse_line
from ..fast import config
from . import wire
from .arguments import only, optional_boolean, optional_language
from .blocks import TextBlock, ToolResult
from .facade import ActionResult, Facade
from .observation import observation


@dataclass(frozen=True)
class BatchOptions:
    lines: tuple[str, ...]
    language: str
    observe_after: bool
    include_picture: bool


def act(facade: Facade, arguments: dict) -> ToolResult:
    """Run one batch of action lines and, when asked, observe after it."""
    options = _read_batch_options(arguments)

    with facade.serialize():
        return _run_batch(facade, options)


def _read_batch_options(arguments: dict) -> BatchOptions:
    only(arguments, frozenset({"lines", "language", "observe_after", "include_picture"}))
    lines = _read_action_lines(arguments)
    observe_after = optional_boolean(arguments, "observe_after")
    include_picture = optional_boolean(arguments, "include_picture")

    if "include_picture" in arguments and not observe_after:
        raise wire.RpcError(wire.INVALID_PARAMS, '"include_picture" needs "observe_after": true')

    limit = _chain_lines_limit()
    if len(lines) > limit:
        raise wire.RpcError(wire.INVALID_PARAMS, f'"lines" takes at most {limit} entries')

    language = optional_language(arguments)

    return BatchOptions(
        lines=tuple(lines),
        language=language,
        observe_after=observe_after,
        include_picture=include_picture,
    )


def _read_action_lines(arguments: dict) -> list[str]:
    lines = arguments.get("lines")
    if not isinstance(lines, list) or not lines or not all(isinstance(line, str) for line in lines):
        raise wire.RpcError(wire.INVALID_PARAMS, '"lines" must be a non-empty array of strings')

    return lines


def _chain_lines_limit() -> int:
    limit = config().get("chain_lines")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise wire.RpcError(wire.INVALID_PARAMS, 'data/fast.yaml "chain_lines" must be a positive integer')

    return limit


def _run_batch(facade: Facade, options: BatchOptions) -> ToolResult:
    outcomes: list[str] = []

    for line in options.lines:
        try:
            action = parse_line(line)
        except ParseError as error:
            outcomes.append(f"invalid: {line} ({error})")
            return ToolResult((TextBlock("\n".join(outcomes)),), is_error=True)

        if action is None:
            continue

        outcome = facade.act(action, options.language)
        outcomes.append(_format_outcome(outcome))

        if not outcome.is_ok:
            return ToolResult((TextBlock("\n".join(outcomes)),), is_error=True)

    return _result_after_batch(facade, outcomes, options)


def _result_after_batch(facade: Facade, outcomes: list[str], options: BatchOptions) -> ToolResult:
    text = "\n".join(outcomes) or "no action lines"
    if not options.observe_after:
        return ToolResult((TextBlock(text),))

    try:
        observed = observation(facade, options.include_picture)
    except Exception as error:  # noqa: BLE001  observing fails without repeating the batch
        failed = f"{text}\nobserve failed: {type(error).__name__}"
        return ToolResult((TextBlock(failed),), is_error=True)

    return ToolResult((TextBlock(text), *observed.blocks), is_error=observed.is_error)


def _format_outcome(outcome: ActionResult) -> str:
    parts = [outcome.status, outcome.line]
    if outcome.detail:
        parts.append(outcome.detail)

    return " ".join(parts)
