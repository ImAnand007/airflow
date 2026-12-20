from __future__ import annotations

from dataclasses import dataclass

from . import menumarks, references, target, visible
from .actions import Action
from .executor import REFUSED
from .fast import READY, Step
from .grounding import Query, local_encoder
from .live_results import _safe_error_message
from .revision import is_same_element
from .routing import Target
from .snapshot import Snapshot


@dataclass(frozen=True)
class Selection:
    screen: Snapshot
    action: Action
    missing: str


class ScreenNavigation:
    def _resolve_search(self, step: Step, code: str) -> Step | None:
        if self.halted or self.fired or self.ex.stop.is_set() or target.window_closed():
            return None

        ticket = self.revision.ticket(step.index)
        request = references.resolve(step, self.session.brain, self.review.topic(step))
        if not request or self.ex.stop.is_set() or not self.revision.is_current(ticket) or target.window_closed():
            return None

        commands = self.router.parse(request, code, final=True, site=self.site)
        if len(commands) != 1:
            return None

        bound = commands[0]
        if bound.intent not in {"search", "play"} or bound.status != READY or bound.is_private:
            return None

        return bound if bound.line and bound.line.startswith("open_url ") else None

    def _resolve_mark(self, step: Step, code: str, shape: str) -> Selection | None:
        reader = self.session.reader
        if step.control and step.control.target is Target.STATUS:
            screen = menumarks.locate(reader, step.control)
            if screen is None:
                self.halted = menumarks.missing(code)
                return None
        elif hasattr(reader, "running_apps"):
            query = Query(step.text, local_encoder(self.session.brain))
            screen = menumarks.discover(reader, query, self._read_fresh())
            if screen is None:
                return None
        else:
            return None

        return Selection(screen, Action("draw", target=1, shape=shape), menumarks.missing(code))

    def _resolve_entry(self, step: Step, code: str) -> Selection | None:
        encoder = local_encoder(self.session.brain)
        if not step.control and not (step.intent == "open" and encoder and not step.ordinal and self._final_request):
            return None

        screen = self._read_fresh()
        choice = visible.find(screen, step.control, Query(step.text, encoder))
        scope = step.control.target if step.control else Target.TOPIC
        missing = visible.missing(scope, code)
        if not choice.element:
            if step.control or choice.ambiguous:
                self.halted = missing
            return None

        action = Action("press", target=choice.element.id)
        if encoder and scope is Target.TOPIC:
            fresh = self._read_fresh()
            if not is_same_element(screen, fresh, action) or not visible.same_entries(screen, fresh):
                self.halted = missing
                return None
            screen = fresh

        return Selection(screen, action, missing)

    def _visible_clause(self, step: Step, code: str, started: float) -> bool:
        ticket = self.revision.ticket(step.index)
        shape = self._point_shape(step, code)
        if step.control and step.control.target is Target.STATUS:
            shape = shape or "arrow"
        if shape:
            selection = self._resolve_mark(step, code, shape)
        else:
            selection = self._resolve_entry(step, code)

        if self.ex.stop.is_set() or not self.revision.is_current(ticket) or target.window_closed():
            self.halted = "the screen request was interrupted"
            return True
        if selection is None:
            return bool(self.halted)

        result = self.ex.run(selection.action, selection.screen, code)
        if not result.ok and result.status != REFUSED:
            self.halted = _safe_error_message(result.detail) or selection.missing

        self.brain_reports.append(self._result_report(step, code, started, result, result.detail))
        return True
