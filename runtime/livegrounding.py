from __future__ import annotations

from dataclasses import dataclass

from . import menumarks, references, target, visible
from .actions import Action
from .executor import DONE, REFUSED
from .fast import READY, Step
from .grounding import Query, local_encoder
from .live_results import _safe_error_message
from .revision import is_same_element
from .routing import Target
from .session_types import Report
from .site_urls import player_key, site_fact
from .snapshot import Snapshot

LEAVES_THE_APP = ("open_url",)      # what is in front is played where it is, never looked for on a site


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
        if bound.intent not in {"search", "play"} or bound.status != READY:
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

    def _resolve_playback(self, step: Step, code: str) -> Selection | None:
        """What plays what is in front: its page's own key, or its only play button, which goes on from where it is."""
        screen, missing = self._read_fresh(), visible.missing(Target.MEDIA, code)
        is_from_start, is_described = step.control.is_from_start, step.control.is_described
        button = visible.find(screen, step.control, Query(step.text, None)).element
        key, address = "restart" if is_from_start else "resume", self._front_url() or ""
        is_on_a_video = bool(player_key(address, key)) and site_fact(address, "result_path") in address
        if is_on_a_video and (is_from_start or button is None and not is_described):
            return Selection(screen, Action("key", text=f"player.{key}"), missing)
        if button is None or is_from_start and self._beyond_local(step, Report(lang=code, transcript=step.text)):
            return None

        return Selection(screen, Action("press", target=button.id), missing)

    def _plan_playback(self, step: Step, code: str, started: float, otherwise: str) -> str:
        """Let the planner find how the app in front plays, without leaving it.

        Returns:
            An empty text when the planner was asked, else the reason given to halt.
        """
        local = Report(lang=code, transcript=step.text)
        if step.control.target not in (Target.MEDIA, Target.PLAY) or not self._beyond_local(step, local):
            return otherwise

        done = [line for line, status, *_ in self.results if status == DONE]
        self.brain_reports.append(self._escalate(step, local, code, started, done, LEAVES_THE_APP, learn=False))

        return ""

    def _visible_clause(self, step: Step, code: str, started: float) -> bool:
        ticket = self.revision.ticket(step.index)
        shape = self._point_shape(step, code)
        is_playback = step.control is not None and step.control.target is Target.MEDIA and not shape
        if step.control and step.control.target is Target.STATUS:
            shape = shape or "arrow"
        if shape:
            selection = self._resolve_mark(step, code, shape)
        elif is_playback:
            selection = self._resolve_playback(step, code)
        else:
            selection = self._resolve_entry(step, code)

        if self.ex.stop.is_set() or not self.revision.is_current(ticket) or target.window_closed():
            self.halted = "the screen request was interrupted"
            return True
        if selection is None and is_playback:
            self.halted = self._plan_playback(step, code, started, visible.missing(Target.MEDIA, code))
            return True
        if selection is None:
            return bool(self.halted)

        result = self.ex.run(selection.action, selection.screen, code)
        if not result.ok and result.status != REFUSED:
            self.halted = _safe_error_message(result.detail) or selection.missing

        self.brain_reports.append(self._result_report(step, code, started, result, result.detail))
        return True
