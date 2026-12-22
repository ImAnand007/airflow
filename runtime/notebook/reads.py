from collections.abc import Callable

from ..pagenote import CONTROLS_PAGE_NOTE
from .limits import PLACE_CHARS
from .memory import Notebook

AS_LAST_SEEN = "{title}, as last seen after {place}"


class PageReads:
    def __init__(self) -> None:
        self.notebook = Notebook()
        self.notice = ""

    @property
    def has_evidence(self) -> bool:
        """Whether a successful read happened in this task."""
        return bool(self.notebook)

    def remember(self, note: str, rows: list[str]) -> None:
        """Keep a successful read, or show a denial or failure without storing it."""
        if note == CONTROLS_PAGE_NOTE:
            self.notebook.clear()
            self.notice = note
            return

        if self.notebook.remember(note, rows):
            self.notice = ""
            return

        self.notice = note

    def keep_place(self, place: str, read: Callable[[], tuple[str, list[str]]]) -> None:
        """Keep the text of a part of the app that the task came back to: the planner sees only the screen in front.

        Args:
            place: The step that brought it back, empty when none did.
            read: How to read what is in front.
        """
        if not place:
            return

        note, rows = read()
        if len(rows) > 1:
            title = AS_LAST_SEEN.format(title=rows[0], place=place)
            self.notebook.remember(note, [title, rows[1][:PLACE_CHARS]], place)

    def turn_notes(self, *, controls: bool) -> list[str]:
        """Return the task notes and clear page content in controls mode."""
        if controls:
            self.notebook.clear()

        return self._notes()

    def finish(self, controls: bool) -> list[str]:
        """Hand the final notes to the closing answer and release the task notebook."""
        notes = self.turn_notes(controls=controls)
        self.clear()
        return notes

    def clear(self) -> None:
        """Forget the task's reads and any notice."""
        self.notebook.clear()
        self.notice = ""

    def _notes(self) -> list[str]:
        notes = self.notebook.notes()
        if self.notice:
            notes.append(self.notice)

        return notes
