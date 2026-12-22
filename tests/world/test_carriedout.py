from __future__ import annotations

import pytest

from runtime.actions import Action, parse_line
from runtime.result import Result
from runtime.snapshot import Snapshot
from runtime.world import store
from runtime.world.schema import App, Request, Skill, World

from .desk import NOTES, Desk, ask

SKILL = Skill("mark", NOTES["bundle_id"], (parse_line("key cmd+b"),), wins=2)
KNOWN = World({SKILL.app: App(SKILL.app, "Notes")}, {"mark": SKILL},
              (Request("mark the text", "en", (parse_line('run "mark"'),), wins=1),))


class Marking(Desk):
    def __init__(self, shows: bool) -> None:
        super().__init__()
        self.app, self.shows = NOTES, shows

    def run(self, action: Action, snap: Snapshot | None, lang: str, wait: bool = True) -> Result:
        if self.shows and action.verb == "key":
            self.rows = ["Marked"]
        return super().run(action, snap, lang, wait)


@pytest.mark.parametrize(("shows", "cloud", "asks"), [(True, True, False), (True, False, False), (False, False, False),
                                                      (False, True, True)])
def test_a_known_request_is_done_once_and_only_a_planner_looks_at_what_did_not_show(
        shows: bool, cloud: bool, asks: bool, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setenv("FREEFALL_WORLD", "1")
    monkeypatch.setenv("FREEFALL_WORLD_FILE", str(tmp_path / "world.yaml"))
    store.save(KNOWN)

    report, desk, planner = ask("mark the text", ["done"], cloud=cloud, desk=Marking(shows))

    assert report.finished and desk.ran == ["key cmd+b"]
    assert bool(planner.requests) is asks
