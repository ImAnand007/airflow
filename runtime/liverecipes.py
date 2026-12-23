from __future__ import annotations

import time
from dataclasses import replace

from . import writtenhere
from .actions import parse_line
from .describe import line_description
from .executor import REFUSED
from .fast import BRAIN
from .host.events import MEDIA
from .live_results import _action_verb, _failure_summary, _first_failed_result
from .session_policy import public_action_line
from .session_types import Report


def is_system_key(line: str) -> bool:
    """Whether a line presses a key of the whole Mac (the volume, what plays), which no window answers."""
    return line.removeprefix("key ") in MEDIA


class RecipeRunner:
    def _stands_on_what_ran(self) -> bool:
        """Whether the steps before this one happened, and what they opened is in front and ready for a key."""
        if self._app_the_request_opened() is None:
            failed = _first_failed_result(self.results)
            why = f"an earlier step did not happen ({_failure_summary(failed)})" if failed is not None else ""
        else:
            why = self._settle()
        self.halted = self.halted or why

        return not self.halted

    def _recipe(self, step, lang: str, read_each_line: bool = False) -> None:
        """A task that is always done the same way (data/lang: recipes): its lines, in order, on
        this thread, each one waiting for the one before (an app is in front before a key is
        pressed in it). The gate still judges every line.

        read_each_line: read the screen before each line, and again after every line once the
        usual pause has passed, so a line this command did not build (a repeated one) is judged
        where the keys would now land, not on the screen it was first run on.
        """
        self._drain()
        self._note_sent_app()
        acts = any(not line.startswith("answer ") for line in step.recipe)
        if acts and self.submitted > 0 and not self.ex.dry_run and step.intent == "math":
            # Keys for the app an earlier clause opened wait until it is in front, or they go to the wrong place.
            if self.ex.last_opened and not self.ex.wait_front(self.ex.last_opened, timeout=6.0):
                self.halted = "the app that was opened did not come to the front"
                return
            self.session.reader.pump(0.35)
        elif acts and self.submitted > 0 and not self._stands_on_what_ran():
            return
        if step.needs and not writtenhere.is_there(step.needs, self._screen()):
            self._brain_clause(replace(step, status=BRAIN, recipe=(), needs=""), lang)
            return
        t0 = self.t_ref if self.t_ref is not None else time.perf_counter()
        rep = Report(lang=lang, transcript=step.text)
        rep.t0 = t0
        snap = self._screen() if read_each_line else None
        plan = [line for line in step.recipe if line != "@forget" and not line.startswith("answer ")]
        position = 0
        for line in step.recipe:
            if self.ex.stop.is_set() or self.halted:
                break
            if line == "@forget":                     # "that was wrong": what was last remembered or gone to from memory is dropped
                self._forget_last()
                continue
            action = parse_line(line)
            if action.verb == "answer":               # what the user is told (a sum worked out here)
                rep.answer = (action.text or "").strip()
                self.answers.append(rep.answer)
                self.notify("answer", text=rep.answer, lang=lang)
                continue
            position += 1
            res = self.ex.run(action, snap, lang)
            rep.actions.append({"line": res.action, "status": res.status, "detail": "recipe", "fallback": res.fallback,
                                "risk": res.risk, "ms": res.ms, "t": round((time.perf_counter() - t0) * 1e3 - res.ms, 1)})
            self.notify("action", line=line.split(" ")[0], status=res.status,
                        description=line_description(line, lang, res.label), app=res.app or None,
                        step=position, of=len(plan) or None)
            self.log(f"  {res.status:8s} {public_action_line(res.action)}   [recipe]")
            if res.status == REFUSED:
                rep.refused = True
                self.refused = True
                self.halted = "the user said no"
                break
            if not res.ok:
                self.halted = f"a step of the task did not happen ({_action_verb(line)} -> {res.status})"
                break
            if self.ex.dry_run:
                continue
            if (step.intent == "math" and action.verb != "open_app") or is_system_key(line):
                self.session.reader.pump(0.03)            # keys into a calculator, or the volume: nothing to wait for
                continue
            self.session.reader.pump(0.6 if action.verb == "open_app" else 0.35)     # the window or the new document appears
            if read_each_line:
                snap = self._screen()                 # the screen just moved: read where the next line lands
        rep.finished = True
        self.brain_reports.append(rep)
