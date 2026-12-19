from __future__ import annotations

import json
from collections.abc import Iterator

import pytest

from runtime import preferences
from runtime.actions import parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, REFUSED, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Report, Session

SAFARI = {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 7}
NOTES = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 8}
PUBLIC_URL = "https://example.org/"
PRIVATE_URL = "https://www.afip.gob.ar/"
MALFORMED_URL = "http://[broken"


@pytest.fixture(autouse=True)
def clean_preferences() -> Iterator[None]:
    preferences.reset()
    yield
    preferences.reset()


def save_preferences(tmp_path, **values: object) -> None:
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(values), encoding="utf-8")
    preferences.load(str(path))


def enable_browser_commands(tmp_path, **values: object) -> None:
    save_preferences(tmp_path, browser_commands=True, **values)


class Reader:
    def __init__(self, url: str | None = PUBLIC_URL, app: dict | None = None) -> None:
        self.url = url
        self.app = dict(app or SAFARI)

    def front(self) -> dict:
        return dict(self.app)

    def pump(self, seconds: float) -> None:
        pass


class Executor:
    dry_run = True

    def __init__(self, statuses: list[str] | None = None, on_run=None) -> None:
        self.stop = StopFlag()
        self.ran: list[tuple[str, Snapshot]] = []
        self.statuses = list(statuses or [])
        self.on_run = on_run

    def run(self, action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        self.ran.append((action.line(), snap))
        if self.on_run is not None:
            self.on_run(action, self)
        status = self.statuses.pop(0) if self.statuses else DONE

        return Result(status, action.line())


class Planner:
    cloud = True
    sees_content = True

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.last = None

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str],
             notes: list[str] | None = None, picture: str | None = None,
             system: str | None = None, conversation=None) -> Iterator:
        self.calls.append({"snap": snap, "history": list(history), "notes": list(notes or []),
                           "picture": picture, "system": system, "conversation": conversation})
        self.last = Call(provider="fake", model="fake")
        yield from parse(self.replies.pop(0) if self.replies else "done")


class LocalPlanner(Planner):
    cloud = False


class ScriptedSession(Session):
    def __init__(self, planner: Planner, executor: Executor, reader: Reader,
                 snapshots: list[Snapshot]) -> None:
        super().__init__(planner, executor, reader, log=lambda *_: None, watch_factory=lambda: None)
        self.snapshots = list(snapshots)
        self.screen_reads = 0
        self.written: list[Report] = []

    def _front_url(self) -> str | None:
        return self.reader.url

    def _read_front(self, heard: object) -> Snapshot:
        self.screen_reads += 1

        return self.snapshots[0] if len(self.snapshots) == 1 else self.snapshots.pop(0)

    def _write(self, report: Report) -> None:
        self.written.append(report)


def page() -> Snapshot:
    return Snapshot(app=dict(SAFARI), window="Private title", texts=["Private page text"],
                    elements=[Element(1, "AXButton", "button", "Private button", handle="h")])


def make_session(tmp_path, replies: list[str], *, url: str | None = PUBLIC_URL, app: dict | None = None,
                 statuses: list[str] | None = None, on_run=None,
                 planner_class: type[Planner] = Planner) -> tuple[ScriptedSession, Planner, Executor]:
    planner = planner_class(replies)
    executor = Executor(statuses=statuses, on_run=on_run)
    session = ScriptedSession(planner, executor, Reader(url, app), [page()])

    return session, planner, executor


def test_initial_browser_command_is_request_only_even_with_a_valid_public_address(tmp_path) -> None:
    enable_browser_commands(tmp_path)
    session, planner, executor = make_session(tmp_path, ["done"])

    report = session.handle("open the example site", "en", history=['type #1 "private history"'],
                            first_snap=page(), first_plan=parse("press #1"), browser_command=True)

    call = planner.calls[0]
    assert report.finished and report.actions == []
    assert call["snap"].app == {} and call["snap"].elements == [] and call["snap"].texts == []
    assert call["snap"].window == "" and call["snap"].serialize() == 'app ""'
    assert call["history"] == [] and call["notes"] == []
    assert call["picture"] is None and call["system"] is None and call["conversation"] is None
    assert executor.ran == [] and session.screen_reads == 0


@pytest.mark.parametrize("line", [
    'press #1', 'type "secret"', "key cmd+l", 'open_path "~/Downloads"',
    "read", "look", "wait", "long", "scroll down", 'confirm "ok"',
])
def test_request_only_rejects_actions_outside_the_allowed_set(tmp_path, line: str) -> None:
    enable_browser_commands(tmp_path)
    session, planner, executor = make_session(tmp_path, [line])

    report = session.handle("do the thing", "en", browser_command=True)

    assert len(planner.calls) == 1 and planner.calls[0]["snap"].elements == []
    assert executor.ran == [] and session.screen_reads == 0
    assert len(report.actions) == 1 and report.actions[0]["status"] == "skipped"


@pytest.mark.parametrize("line", ['open_url "https://example.org/"', 'open_app "Notes"'])
def test_successful_open_waits_for_fresh_non_private_context_before_leaving_blind(tmp_path,
                                                                                    line: str) -> None:
    enable_browser_commands(tmp_path)
    holder: dict[str, Reader] = {}

    def update_place(action, executor: Executor) -> None:
        holder["reader"].url = PUBLIC_URL if action.verb == "open_url" else None
        holder["reader"].app = dict(SAFARI if action.verb == "open_url" else NOTES)

    session, planner, executor = make_session(tmp_path, [line, "done"], url=None,
                                              on_run=update_place)
    holder["reader"] = session.reader

    if line.startswith("open_app"):
        session.snapshots[0].app = NOTES
    report = session.handle("open it", "en", browser_command=True)

    assert report.finished and session.screen_reads == 1
    assert len(executor.ran) == 1 and executor.ran[0][1].app == {}
    assert planner.calls[0]["snap"].elements == [] and planner.calls[0]["history"] == []
    assert [element.label for element in planner.calls[1]["snap"].elements] == ["Private button"]
    assert planner.calls[1]["notes"] and planner.calls[1]["notes"][0].startswith("In front:")


def test_a_private_destination_ends_planning_with_no_second_cloud_request(tmp_path) -> None:
    enable_browser_commands(tmp_path)
    holder: dict[str, Reader] = {}

    def navigate_private(action, executor: Executor) -> None:
        holder["reader"].url = PRIVATE_URL

    session, planner, executor = make_session(tmp_path, ['open_url "https://www.afip.gob.ar/"', "done"],
                                              url=None, on_run=navigate_private)
    holder["reader"] = session.reader

    report = session.handle("go to the bank", "en", browser_command=True)

    assert report.stopped and report.error and session.screen_reads == 0
    assert len(planner.calls) == 1
    assert all(call["snap"].elements == [] and call["history"] == [] and call["notes"] == []
               for call in planner.calls)
    assert [line for line, _ in executor.ran] == ['open_url "https://www.afip.gob.ar/"']


@pytest.mark.parametrize("case", ["private_site", "configured_private_app"])
def test_confirmed_private_place_never_runs_a_blind_command(tmp_path, case: str) -> None:
    if case == "private_site":
        enable_browser_commands(tmp_path)
        session, planner, executor = make_session(tmp_path, ["done"], url=PRIVATE_URL)
    else:
        enable_browser_commands(tmp_path, private_apps=["com.example.private"])
        session, planner, executor = make_session(
            tmp_path, ["done"], url=PUBLIC_URL, app={"name": "Private", "bundle_id": "com.example.private", "pid": 1},
        )

    report = session.handle("open something", "en", browser_command=True)

    assert planner.calls == [] and executor.ran == [] and session.screen_reads == 0
    assert report.stopped and report.error and report.actions == []


def test_malformed_address_bails_without_planning_or_reading(tmp_path) -> None:
    enable_browser_commands(tmp_path)
    session, planner, executor = make_session(tmp_path, ["done"], url=MALFORMED_URL)

    report = session.handle("go somewhere", "en", browser_command=True)

    assert planner.calls == [] and executor.ran == [] and session.screen_reads == 0
    assert report.stopped and report.error and report.actions == []


def test_revoked_preference_rejects_a_pending_browser_command(tmp_path) -> None:
    save_preferences(tmp_path, browser_commands=False)
    session, planner, executor = make_session(tmp_path, ["done"])

    report = session.handle("use this page", "en", history=['type #1 "earlier"'],
                            first_snap=page(), browser_command=True)

    assert report.stopped and not report.finished
    assert not planner.calls and not executor.ran


def test_without_the_flag_existing_privacy_behavior_is_preserved(tmp_path) -> None:
    enable_browser_commands(tmp_path)
    session, planner, executor = make_session(tmp_path, ["done"])

    report = session.handle("use this page", "en", history=['type #1 "earlier"'], first_snap=page())

    assert report.finished and executor.ran == []
    assert [element.label for element in planner.calls[0]["snap"].elements] == ["Private button"]
    assert planner.calls[0]["history"] == ['type #1 "earlier"']


def test_local_planner_is_never_blind_under_the_cloud_only_flag(tmp_path) -> None:
    enable_browser_commands(tmp_path)
    session, planner, executor = make_session(tmp_path, ["done"], planner_class=LocalPlanner,
                                              url=PRIVATE_URL)

    session.handle("use this page", "en", first_snap=page(), browser_command=True)

    assert [element.label for element in planner.calls[0]["snap"].elements] == ["Private button"]


def test_regular_forbid_still_blocks_an_allowed_open_in_blind_mode(tmp_path) -> None:
    enable_browser_commands(tmp_path)
    session, planner, executor = make_session(tmp_path, ['open_url "https://example.org/"\ndone'])

    report = session.handle("go there", "en", forbid=("open_url",), browser_command=True)

    assert executor.ran == [] and not report.finished
    assert report.actions and report.actions[0]["status"] == "skipped"


def test_executor_refusal_preserves_consent_and_stops_the_command(tmp_path) -> None:
    enable_browser_commands(tmp_path)
    session, planner, executor = make_session(tmp_path, ['open_url "https://example.org/"\ndone'],
                                              statuses=[REFUSED])

    report = session.handle("go there", "en", browser_command=True)

    assert report.refused and not report.finished
    assert [line for line, _ in executor.ran] == ['open_url "https://example.org/"']
    assert len(planner.calls) == 1
