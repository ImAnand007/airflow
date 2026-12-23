from __future__ import annotations

from typing import TYPE_CHECKING

from .actions import parse_line
from .doctor import RUN_COMMAND
from .ownplanner import reason_fields

if TYPE_CHECKING:
    from .live import LiveReport

NOTE = "note "


def closing_lines(report: LiveReport, is_typed: bool) -> list[str]:
    """What a terminal prints after a command, where no panel shows its answer and there are no settings.

    Args:
        report: How the command ended.
        is_typed: Whether it was typed as an option: nothing else tells its answer then.
    """
    lines = [f"  » {text}" for text in _told(report)] if is_typed else []
    if reason_fields(report.error, report.lang):
        lines.append(f"  to connect a model from this terminal: {RUN_COMMAND} --doctor")

    return lines


def _told(report: LiveReport) -> list[str]:
    notes = [parse_line(entry["line"]) for entry in report.actions if entry["line"].startswith(NOTE)]

    return [text for text in (*(note.text for note in notes if note is not None), report.answer) if text]
