from __future__ import annotations

from benchmark.speed.schema import AppBehavior, Scenario

WINDOW_LABELS = ("New", "Open", "Duplicate", "Move", "Copy", "Delete", "Share", "Save")
NOTES = AppBehavior(name="Notes", bundle_id="com.apple.Notes", labels=WINDOW_LABELS)
BOARD = AppBehavior(name="Whiteboard", bundle_id="com.apple.Freeform", labels=WINDOW_LABELS)
# An app that shows what came of an action only after a delay, the way a page that loads or a
# list that fills in does: the loop has to wait for it instead of sleeping a fixed time.
SLOW_NOTES = AppBehavior(name="Notes", bundle_id="com.apple.Notes", labels=WINDOW_LABELS,
                         report_delay_ms=120.0)
# Eight strokes on one surface. Consecutive strokes that name the same verb, target and text are
# collapsed by the loop's repeat guard, so every stroke of the drawing carries its own text.
EIGHT_STROKES = tuple(f'draw text #1 "stroke {index}"' for index in range(1, 9))


def all_scenarios() -> tuple[Scenario, ...]:
    """Every scenario the benchmark runs, each one a reply shape the loop must handle."""
    return (
        Scenario(name="one-line", request="open notes", lang="en",
                 replies=(('open_app "Notes"', "done"),), app=NOTES, expected_actions=1),
        Scenario(name="three-lines-one-reply", request="open notes, save it and write hello", lang="en",
                 replies=(('open_app "Notes"', "key cmd+s", 'type "hello"', "done"),), app=NOTES, expected_actions=3),
        Scenario(name="two-rounds", request="abrí notas y después movelo", lang="es",
                 replies=(("press #2",), ("press #5", "done")), app=NOTES, expected_actions=2),
        Scenario(name="eight-strokes", request="draw eight strokes on the board", lang="en",
                 replies=((*EIGHT_STROKES, "done"),), app=BOARD, expected_actions=8),
        Scenario(name="ends-with-done", request="open the first control and finish", lang="en",
                 replies=(("press #2", "done"),), app=NOTES, expected_actions=1),
        Scenario(name="app-reports-late", request="abrí notas y después movelo", lang="es",
                 replies=(("press #2",), ("press #5", "done")), app=SLOW_NOTES, expected_actions=2),
    )
