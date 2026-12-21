from ..pagenote import CONTROLS_PAGE_NOTE
from .memory import Notebook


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
