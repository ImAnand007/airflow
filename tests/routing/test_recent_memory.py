from __future__ import annotations

import inspect

from runtime import recent
from runtime.binding import Binding
from runtime.snapshot import Snapshot


class Report:
    def __init__(self, lines=(), *, failed=(), refused=False, error="") -> None:
        done = ({"line": line, "status": "done"} for line in lines)
        other = ({"line": line, "status": "failed"} for line in failed)
        self.actions = [*done, *other]
        self.refused = refused
        self.error = error


class Brain:
    sees_content = True

    def __init__(self) -> None:
        self.notes: list[list[str]] = []

    def plan(self, lang, transcript, snap, history, notes=None):
        self.notes.append(list(notes or []))
        return iter(())


class Session:
    def __init__(self, brain: object | None = None) -> None:
        self.brain = brain or Brain()


class _ControlsBrain(Brain):
    sees_content = False


class _PictureBrain(Brain):
    def plan(self, lang, transcript, snap, history, notes=None, picture=None):
        self.notes.append(list(notes or []))
        return iter(())


def screen(window="Notes", url="", bundle="com.apple.Notes") -> Snapshot:
    return Snapshot(app={"bundle_id": bundle}, binding=Binding(window=window, url=url))


def ticker(values):
    clock = iter(values)
    return lambda: next(clock)


def remembered(clock=None) -> recent.Recent:
    store = recent.Recent(clock=clock or (lambda: 0.0))
    store.record(screen(), recent.Exchange.of("open the settings", Report(("press #4",)), False))
    return store


def note_of(store: recent.Recent, snapshot=None, controls=False) -> str:
    use = store.use("none", snapshot or screen(), planner=object())
    session = Session(_ControlsBrain() if controls else Brain())
    with store.attached(session, use):
        list(session.brain.plan("en", "now drag it", None, [], []))
    return session.brain.notes[0][0] if session.brain.notes and session.brain.notes[0] else ""


def test_only_the_last_four_requests_are_kept() -> None:
    store = remembered()
    for index in range(6):
        store.record(screen(), recent.Exchange.of(f"request {index}", Report((f"press #{index}",)), False))

    text = note_of(store)

    assert "request 5" in text and "request 2" in text
    assert "request 1" not in text and "open the settings" not in text


def test_an_exchange_older_than_the_limit_is_forgotten() -> None:
    store = recent.Recent(clock=ticker([0.0, recent.MAX_AGE_IN_SECONDS + 1.0]))
    store.record(screen(), recent.Exchange.of("open the settings", Report(("press #4",)), False))

    use = store.use("none", screen(), planner=object())

    assert use.active is False


def test_the_memory_is_cleared_when_the_window_changes() -> None:
    store = remembered()

    use = store.use("none", screen(window="Mail"), planner=object())

    assert use.active is False and note_of(store) == ""


def test_the_memory_is_cleared_when_the_document_changes() -> None:
    store = remembered()

    use = store.use("none", screen(url="https://elsewhere"), planner=object())

    assert use.active is False and note_of(store) == ""


def test_the_memory_is_cleared_when_the_app_changes() -> None:
    store = remembered()

    use = store.use("none", screen(bundle="com.example.other"), planner=object())

    assert use.active is False and note_of(store) == ""


def test_a_request_the_rules_named_is_not_a_followup() -> None:
    store = remembered()

    use = store.use("open", screen(), planner=object())

    assert use.active is False


def test_a_request_the_rules_named_still_carries_the_memory_to_the_planner() -> None:
    store = remembered()

    use = store.use("open", screen(), planner=object())

    assert use.active is False and use.should_attach is True


def test_a_request_the_rules_named_keeps_no_memory_without_a_planner() -> None:
    store = remembered()

    use = store.use("open", screen(), planner=None)

    assert use.active is False and use.should_attach is False


def test_the_planner_is_told_the_earlier_request_for_a_request_the_rules_named() -> None:
    store = remembered()
    use = store.use("open", screen(), planner=object())
    session = Session()

    with store.attached(session, use):
        list(session.brain.plan("en", "open notes", None, [], []))

    notes = session.brain.notes[0]
    assert notes[0].startswith("Earlier in this window") and "open the settings" in notes[0]


def test_a_followup_needs_a_planner_to_go_to() -> None:
    store = remembered()

    use = store.use("none", screen(), planner=None)

    assert use.active is False


def test_a_followup_of_a_task_keeps_the_task_nature() -> None:
    store = recent.Recent(clock=lambda: 0.0)
    store.record(screen(), recent.Exchange.of("open the settings", Report(("press #4",)), True))

    use = store.use("none", screen(), planner=object())

    assert use.active is True and use.is_task is True


def test_nothing_is_kept_for_a_private_place() -> None:
    store = remembered()
    store.record(screen(bundle="com.apple.mail"), recent.Exchange.of("read my mail", Report(("press #1",)), False))

    use = store.use("none", screen(), planner=object())

    assert use.active is False


def test_a_browser_page_without_a_readable_address_keeps_nothing() -> None:
    store = recent.Recent(clock=lambda: 0.0)
    store.record(screen(bundle="com.apple.Safari"), recent.Exchange.of("search", Report(("press #1",)), False))

    use = store.use("none", screen(bundle="com.apple.Safari"), planner=object())

    assert use.active is False


def test_the_planner_is_given_the_kept_requests_as_a_note() -> None:
    store = remembered()
    use = store.use("none", screen(), planner=object())
    session = Session()

    with store.attached(session, use):
        list(session.brain.plan("en", "now drag it", None, [], ["an app note"]))

    notes = session.brain.notes[0]
    assert notes[0] == "an app note" and notes[1].startswith("Earlier in this window")
    assert "open the settings" in notes[1] and "press #4" in notes[1]


def test_the_planner_brain_is_restored_after_the_followup() -> None:
    store = remembered()
    use = store.use("none", screen(), planner=object())
    session = Session()
    original = session.brain

    with store.attached(session, use):
        assert session.brain is not original

    assert session.brain is original


def test_a_followup_forwards_attribute_writes_to_the_brain_it_wraps() -> None:
    store = remembered()
    use = store.use("none", screen(), planner=object())
    session = Session()
    original = session.brain

    with store.attached(session, use):
        session.brain.tier = "thinking"
        session.brain.vault = "the vault"

    assert original.tier == "thinking" and original.vault == "the vault"


def test_a_controls_only_planner_is_told_the_actions_without_their_arguments() -> None:
    store = recent.Recent(clock=lambda: 0.0)
    store.record(screen(), recent.Exchange.of("log in", Report(('type #7 "hunter2"',)), False))

    text = note_of(store, controls=True)

    assert "type #7" in text and "hunter2" not in text


def test_no_note_is_attached_without_a_followup() -> None:
    session = Session()

    with remembered().attached(session, recent.INACTIVE):
        list(session.brain.plan("en", "open notes", None, [], []))

    assert session.brain.notes == [[]]


def test_a_followup_keeps_the_plan_signature_of_the_brain_it_wraps() -> None:
    store = remembered()
    use = store.use("none", screen(), planner=object())
    session = Session(_PictureBrain())
    original = inspect.signature(session.brain.plan)

    with store.attached(session, use):
        assert inspect.signature(session.brain.plan) == original


def test_a_followup_is_not_offered_a_picture_the_brain_cannot_read() -> None:
    store = remembered()
    use = store.use("none", screen(), planner=object())
    session = Session(Brain())

    with store.attached(session, use):
        assert "picture" not in inspect.signature(session.brain.plan).parameters
