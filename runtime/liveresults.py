from __future__ import annotations

import time

from .actions import parse_line
from .browserread import is_browser_bundle
from .snapshot import Element, Snapshot
from .executor import DONE, REFUSED, Result
from .fast import BRAIN, Step, config, site_fact
from .live_results import _CATEGORY_ACTION, _action_verb, _safe_error_message
from .namedcontrol import action_for
from .result_links import ResultLinkRules, rank_result_links, site_name, site_name_candidates
from .session_types import Report


_CATEGORY_RESULT = "result"
_CATEGORY_NAMED_RESULT = "named result"
_CATEGORY_NAMED = "named control"


def _native_list(snapshot: Snapshot) -> bool:
    bundle = (snapshot.app or {}).get("bundle_id")
    return bool(bundle) and not is_browser_bundle(bundle) and not any(item.in_web for item in snapshot.elements)


def _visible_rows(snapshot: Snapshot) -> list[Element]:
    rows = {}
    for item in snapshot.elements:
        if item.kind in ("row", "cell") and item.enabled and item.label and not item.offscreen:
            rows.setdefault(item.label, item)

    return list(rows.values())


class ResultNavigation:
    def _follow(self, step, lang: str) -> None:
        """After a step that went to a page of results, open its nth one: "play X" is a search
        for X and then the first result. Nothing is guessed when the results do not come."""
        if self.ex.dry_run or self.ex.stop.is_set():
            return
        why = self._settle()
        if why:
            self.halted = why
            return
        t0 = self.t_ref if self.t_ref is not None else time.perf_counter()
        r = self._nth_result(Step(step.index, step.intent, BRAIN, None, step.text, ordinal=step.follow), lang, t0)
        if r is not None:
            self.brain_reports.append(r)

    def _result_links(self, snap, front: str | None, n: int) -> tuple[list, bool]:
        """The results the page in front shows, in the order of the page, and whether they are
        links that leave it (a search engine's). At least `n` are wanted."""
        # "the first" one in view. A link that leaves the site is not one of its results: at
        # the top of a page of results it is an ad (asked for a singer's music, the first link
        # of the video site once opened an online game's page).
        # On a search engine it is the other way round: its results are the links that leave
        # it, and what stays ("only results from this site", "more like this") is its own.
        outward = site_fact(front, "result_links") == "external"
        rules = ResultLinkRules(
            outward=outward,
            skip_parts=tuple(site_fact(front, "result_skip") or ()),
            minimum_label_chars=config().get("result_min_chars", 22),
            result_path=site_fact(front, "result_path"),
        )
        return rank_result_links(snap.elements, rules, n), outward

    def _press_result(self, el, snap, lang: str) -> Result:
        """Press a result once through its accessibility element, without a follow-up pointer click."""
        return self.ex.run(parse_line(f"press #{el.id}"), snap, lang)

    def _result_report(self, step, lang: str, t0: float, res, detail: str, category: str = _CATEGORY_ACTION) -> Report:
        rep = Report(lang=lang, transcript=step.text)
        rep.actions.append({"line": res.action, "status": res.status, "detail": detail, "fallback": res.fallback,
                            "risk": res.risk, "ms": res.ms, "label": res.label, "app": res.app,
                            "t": round((time.perf_counter() - t0) * 1e3 - res.ms, 1)})
        rep.finished = True
        rep.t0 = t0
        if res.status == REFUSED:
            rep.refused = True
            self.refused, self.halted = True, "the user said no"      # a no ends the whole command
        self.log(f"  {res.status:8s} {_action_verb(res.action)}   [{category}]")
        return rep

    def _named_clause(self, step: Step, lang: str, snap: Snapshot | None, t0: float) -> bool:
        """Press the only control whose whole name was said, with nobody asked. False when there is none."""
        if self.ex.dry_run or step.ordinal or step.intent in ("task", "goal"):
            return False
        try:
            snap = snap or self._screen()
        except Exception:  # noqa: BLE001  a window that cannot be read names no control: the request goes the usual way
            return False
        action = action_for(step.text, lang, snap)
        if action is None:
            return False

        result = self.ex.run(action, snap, lang)
        self.brain_reports.append(self._result_report(step, lang, t0, result, "named whole", _CATEGORY_NAMED))
        if not result.ok and result.status != REFUSED:
            self.halted = _safe_error_message(result.detail) or "the control could not be pressed"

        return True

    def _nth_result(self, step, lang: str, t0: float) -> Report | None:
        """"The first one", "the second video": press the nth result of the page in front. Results
        are the links of the page's main region, in screen order (not the header's or the menu's)."""
        n, links, snap = step.ordinal, [], None
        deadline = time.monotonic() + config().get("result_wait_s", 6.0)
        while not self.ex.stop.is_set():
            snap = self._read_fresh()
            front = self._front_url()
            links, _ = self._result_links(snap, front, n)
            if not links and not front and _native_list(snap):
                links = _visible_rows(snap)
            if len(links) >= max(n, 1) or time.monotonic() > deadline:
                break
            self.session.reader.pump(0.3)

        if self.ex.stop.is_set():
            return None
        if not links and snap is not None:
            links = _visible_rows(snap)
        origin, destination = self._player_origin, self._player_destination
        self._player_destination = ""
        if not links or n > len(links):
            return None
        el = links[n - 1] if n > 0 else links[-1]
        if (origin and snap.binding and destination and destination != origin.url
                and snap.binding.url == destination and snap.binding.window == origin.window):
            self._player_origin = snap.binding
        is_row_open = (not el.in_web and el.kind in ("row", "cell") and step.intent in ("open", "play")
                       and bool(el.frame) and el.frame[2] > 0 and el.frame[3] > 0)
        if is_row_open:
            res = self.ex.run(parse_line(f"open #{el.id}"), snap, lang)
        else:
            res = self._press_result(el, snap, lang)
        self._player_destination = el.href if res.status == DONE and el.in_web else ""
        return self._result_report(step, lang, t0, res, f"result {n}: {el.label[:50]}", _CATEGORY_RESULT)

    @staticmethod
    def _site_name(href: str) -> str:
        """The name a site goes by in its address: openai for https://www.openai.com/research,
        arca for https://www.arca.gob.ar."""
        return site_name(href, config().get("address_endings", ()))

    def _named_result(self, step, lang: str, t0: float) -> Report | None:
        """"Open the site of X", said on a page of search results: the first result whose site is
        called X is opened, and nobody has to be asked. None when the page in front is not a
        search engine's or no result's site has a name that was said."""
        if site_fact(self._front_url(), "result_links") != "external":
            return None
        said = site_name_candidates(step.text, self.router.pack(lang).app_words)
        if not said:
            return None
        snap = self._read_fresh()
        links, _ = self._result_links(snap, self._front_url(), 1)
        el = next((e for e in links if self._site_name(e.href) in said), None)
        if el is None:
            return None
        res = self._press_result(el, snap, lang)
        return self._result_report(
            step, lang, t0, res, f"the result of {self._site_name(el.href)}", _CATEGORY_NAMED_RESULT
        )
