from __future__ import annotations

from dataclasses import replace

from runtime.actions import parse
from runtime.conversation import Conversation
from runtime.planner import Call
from runtime.snapshot import Snapshot
from tests.planning.test_longtask import BoardSession, Planner


class ConversationPlanner:
    cloud = True

    def __init__(self, replies) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[Conversation | None, object]] = []
        self.last = Call(provider="fake", model="fake")
        self.conversation: Conversation | None = None

    def new_conversation(self) -> Conversation:
        """Start the one exchange of this request, the way the session asks for it."""
        self.conversation = Conversation("SYS")

        return self.conversation

    def plan(self, lang, transcript, snap, history, notes=None, conversation=None, picture=None,
             system=None):
        """Record the exchange and the picture of this round and replay the next reply."""
        self.calls.append((conversation, picture))
        self.last = Call(provider="fake", model="fake")

        yield from parse(self.replies.pop(0) if self.replies else "done")


class SeeingBoard(BoardSession):
    seeing = True


def test_a_picture_turn_keeps_the_conversation_under_look_always() -> None:
    planner = ConversationPlanner(["press #1", "done"])
    session = SeeingBoard(planner, rounds=3)

    session.handle("play a game", "en")

    assert len(planner.calls) == 2
    assert all(conversation is planner.conversation for conversation, _ in planner.calls)
    assert all(picture is not None for _, picture in planner.calls)


def test_a_sight_only_turn_still_starts_the_exchange_again() -> None:
    planner = ConversationPlanner(["press #1 10 10", "done"])
    session = SeeingBoard(planner, rounds=3)

    session.handle("press the black cross", "en", sight=True)

    assert planner.calls and all(conversation is None for conversation, _ in planner.calls)
    assert planner.conversation is not None and planner.conversation.messages == [
        {"role": "system", "content": "SYS"}]


class LoadingPage(SeeingBoard):
    def _read_front(self, heard: object) -> Snapshot:
        """Show a page whose controls come after the first look, as a page that loads does."""
        shown = super()._read_front(heard)
        if self.ex.ran:
            shown.elements = [replace(shown.elements[0], id=place, kind="button", label=f"Card {place}", in_web=True)
                              for place in range(1, 9)]
        return shown


def test_a_sight_only_turn_is_not_repeated_once_the_page_has_names() -> None:
    planner = ConversationPlanner(["press #1 10 10", "done"])
    session = LoadingPage(planner, rounds=3)

    session.handle("press the black cross", "en", sight=True)

    assert [conversation is None for conversation, _ in planner.calls] == [True, False]


def test_a_brain_without_conversation_gets_only_the_picture() -> None:
    planner = Planner(["press #1", "done"])
    session = SeeingBoard(planner, rounds=3)

    session.handle("play a game", "en")

    assert session.ex.ran == ["press #1"]
