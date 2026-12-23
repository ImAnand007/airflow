from __future__ import annotations

import os
from collections.abc import Callable
from typing import TYPE_CHECKING

from . import axtree, busycontrol, fast, savedialog
from .desktopstate.guard import StructuralGuard, record_revision
from .pagenote import CONTROLS_PAGE_NOTE, page_note
from .progress.traversal import Traversal
from .session_policy import takes_conversation
from .session_types import FrontContext, Report

if TYPE_CHECKING:
    from .answerrequest import AnswerRequest
    from .conversation import Conversation
    from .plandispatch import Planner
    from .revision import Revision, Ticket
    from .screencache import ScreenCache, Watch

PAGE_DATE_ORDER = " A field that shows its own order, such as mm/dd/yyyy, takes that one."


def not_answering(snapshot: axtree.Snapshot) -> bool:
    """Whether the app in front did not answer a read of its window."""
    return "cannot complete" in str((snapshot.stats.get("window") or {}).get("error") or "")


def _is_whole(snapshot: axtree.Snapshot) -> bool:
    """Whether a quick read has all of its window, as a longer one would, with no menu open over it."""
    window = snapshot.stats.get("window") or {}
    is_cut = bool(snapshot.stats.get("error") or window.get("error") or window.get("truncated"))

    return snapshot.binding is not None and not snapshot.context_menu and not is_cut


class SessionFront:
    reader: object
    brain: object
    watches: ScreenCache | None
    ex: object
    revision: Revision | None
    generation: int
    monotonic: Callable[[], float]
    _stayed_disabled: busycontrol.Handles = ()
    asked_ahead: Planner | None = None       # answers the first turn of a request that was asked while it was said

    def _stop_if_requested(self, report: Report) -> bool:
        """Mark the report stopped and return whether the stop key is held."""
        if not self.ex.stop.is_set():
            return False
        report.stopped = True
        return True

    def _was_superseded(self, ticket: Ticket | None) -> bool:
        """Whether the request's words changed since `ticket` was issued."""
        return ticket is not None and self.revision is not None and not self.revision.is_current(ticket)

    def _listen(self, snap: axtree.Snapshot | None, front: bool = False) -> tuple[Watch, int] | None:
        """The watch of the app in front and how many notifications it has given so far, taken
        before an action runs (or, with `front`, before the screen is read); None when nothing is
        listening to that app."""
        pid = (snap.app or {}).get("pid") if snap is not None else None
        if front and self.watches is not None and not getattr(self.ex, "dry_run", False):
            try:
                pid = (self.reader.front() or {}).get("pid")
            except Exception:  # noqa: BLE001
                pid = None
        if self.watches is None or not pid or getattr(self.ex, "dry_run", False):
            return None
        try:
            watch = self.watches.watch(int(pid))
            return (watch, watch.mark()) if watch.alive else None
        except Exception:  # noqa: BLE001  listening is a way to wait less, never a reason to fail
            return None

    def _once_it_answers(self, snap: axtree.Snapshot, pressed: object, next_one: object = None) -> axtree.Snapshot:
        """The read the next turn, or the next line on the control `next_one`, goes on from: it waits while a
        just-pressed control is shown as busy."""
        if pressed is None or getattr(self.ex, "dry_run", False):
            return snap
        wait = busycontrol.BusyWait(self._read_again, self.reader.pump, self.ex.stop.is_set, self.monotonic,
                                    float(fast.config().get("busy_wait_s", 3.0)))
        last = busycontrol.Pressed(pressed, next_one)
        snap, self._stayed_disabled = wait.until_enabled(snap, last, self._stayed_disabled)

        return snap

    def _read_again(self) -> axtree.Snapshot:
        self.generation += 1

        return self._read_front(None)

    def _read_front(self, heard: tuple[Watch, int] | Traversal | None) -> axtree.Snapshot:
        """The app in front; while its watch is listening, its last read is given again when
        nothing can have changed since (runtime/reuse.py), at no cost."""
        if isinstance(heard, Traversal):
            return self._read_recorded(
                lambda: axtree.capture(self.reader, menus=False, document=heard.goal.document_scroll))
        if heard is None:
            return self._read_recorded(lambda: axtree.capture(self.reader))

        from . import reuse
        return reuse.capture(self.reader, self.watches, menus=True)

    def _read_after(self, still: axtree.Snapshot | None, heard: tuple[Watch, int] | Traversal | None) -> axtree.Snapshot:
        """The read a turn is planned on: the one that just saw the screen come to rest, whole and still true, or a new
        one."""
        from . import reuse
        needs_another = axtree.is_context_menu_noted() or axtree.is_reading_whole_page() or not reuse.is_enabled()
        if still is None or needs_another or not _is_whole(still):
            return self._read_front(heard)

        guard = StructuralGuard()
        guard.arm(still, self.watches)

        return reuse.with_menus(self.reader, still) if guard.is_current() else self._read_front(heard)

    def _window_only(self) -> axtree.Snapshot:
        return self._read_recorded(
            lambda: axtree.capture(self.reader, menus=False, max_nodes=600, budget_s=0.4))

    def _read_recorded(self, capture: Callable[[], axtree.Snapshot]) -> axtree.Snapshot:
        started = self._listen(None, front=True)
        snapshot = capture()
        if started is not None:
            watch, mark = started
            record_revision(snapshot, watch, start_mark=mark)
        return snapshot

    def _front_url(self) -> str | None:
        """The address of the page in front, or None when the front app is not a browser."""
        from .context import front_url
        return front_url(self.reader)

    def _front_context(self) -> FrontContext:
        """Read the front page address once."""
        try:
            return FrontContext(self._front_url())
        except Exception:  # noqa: BLE001
            return FrontContext(None)

    @staticmethod
    def _is_browser(bundle_id: str | None) -> bool:
        if not bundle_id:
            return False

        from .fast import config
        return bundle_id in (config().get("browser_bundles") or [])

    def _where(self, snap, cloud: bool, front: FrontContext | None = None) -> str:
        """One line that says where the screen is: the app, its window, and for a page its address.
        Without it a planner cannot tell that "back" worked or that a search landed. A window title
        is the document, note or conversation name: never sent to the cloud."""
        app = snap.app or {}
        if front is None:
            front = self._front_context()
        url = front.url
        if cloud:
            said = f"In front: {app.get('name', '')}" + (f" - page {url}" if url else "")
        else:
            said = f"In front: {app.get('name', '')}" + (f" - window \"{snap.window[:80]}\"" if snap.window else "") + (f" - page {url}" if url else "")
        said += self._browser_note()
        try:                                           # known before any date field is on screen: a plan is often written whole
            from . import keys
            order = keys.date_order()
        except Exception:  # noqa: BLE001
            order = ""
        if order:
            said += f"\nOn this system a date is typed into a date field as digits in this order: {order} (never a month's name)."
            said += PAGE_DATE_ORDER if url else ""
        if snap.is_windowless:
            said += "\nThis app is in front with no window open: open one with key cmd+n or with an item of its menus, in the list."
        if snap.dialog:
            said += "\nA dialog is open in this window and waits for an answer: work in it (its fields and buttons are in the list) or close it with key escape."
        if savedialog.is_file_chooser(self.reader, snap):
            said += "\nThis dialog only chooses a file to open: for a new document send key cmd+n from here, without closing it first."
        if savedialog.is_save_panel(self.reader, snap):
            said += "\nThis dialog saves the document: answer it with one save \"folder/name\" line, which fills it and says which file was written."
        if getattr(snap, "context_menu", False):
            said += "\nA context menu is open: its items are the menuitem lines. Press the one you want, or close it with key escape before anything else."
        return said

    def _browser_note(self) -> str:
        """Which browser pages open in, said to the planner: asked for "the web" it otherwise opens the browser it
        knows best by name. The one the person has in front is the one in use, whatever the default is."""
        try:
            from .fast import default_browser
            path = getattr(self.ex, "browser", None) or default_browser()
        except Exception:  # noqa: BLE001
            path = None
        if not path:
            return ""
        name = os.path.basename(path)
        name = name[:-4] if name.endswith(".app") else name
        return (f"\nThe user's browser is {name}: open_url loads a page in it. Never open another browser "
                "unless the user names it.")

    def _field_answer(self, request: AnswerRequest, snapshot: axtree.Snapshot, cloud: bool) -> str:
        """Consult the current page locally when a requested field is missing."""
        answer = request.field_answer(snapshot, [])
        if answer or snapshot.scope:
            return answer or request.abstention()

        _, rows = self._read(cloud)

        return request.field_answer(snapshot, rows) or request.abstention()

    def _conversation(self, cloud: bool) -> Conversation | None:
        from .fast import config
        factory = getattr(self.brain, "new_conversation", None)
        if cloud and callable(factory):
            return factory()
        if not cloud or not config().get("planner_conversation", False) or not takes_conversation(self.brain):
            return None
        from .conversation import Conversation
        from .planner import system_prompt
        return Conversation(system_prompt())

    def _read(self, cloud: bool) -> tuple[str, list[str]]:
        """The text of the page or window in front, as a note for the brain. No page text is read
        when the cloud planner is shown only the names of controls."""
        from . import pagetext
        if cloud and not getattr(self.brain, "sees_content", True):
            return CONTROLS_PAGE_NOTE, []
        got = pagetext.read(self.reader)
        if not got.get("text"):
            return "Page text: (nothing could be read here)", []
        title = str(got.get("title") or "")
        text = str(got["text"])
        return page_note(title, text), [title, text]
