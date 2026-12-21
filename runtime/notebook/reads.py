from ..sessionfront import CONTROLS_PAGE_NOTE, PRIVATE_PAGE_NOTE
from .memory import Notebook

DENIAL_NOTES = frozenset((CONTROLS_PAGE_NOTE, PRIVATE_PAGE_NOTE))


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
        if note in DENIAL_NOTES:
            self.notebook.clear()
            self.notice = note
            return

        if self.notebook.remember(note, rows):
            self.notice = ""
            return

        self.notice = note

    def turn_notes(self, *, is_private: bool, is_blind: bool, controls: bool) -> list[str]:
        """Note text for the next turn, clearing memory at a private, blind or controls boundary."""
        if is_blind or is_private:
            self.clear()
            return []

        if controls:
            self.notebook.clear()

        return self._notes()

    def clear(self) -> None:
        """Forget the task's reads and any notice."""
        self.notebook.clear()
        self.notice = ""

    def _notes(self) -> list[str]:
        notes = self.notebook.notes()
        if self.notice:
            notes.append(self.notice)

        return notes
