from collections.abc import Iterator

from runtime.actions import Action, parse
from runtime.marks import PointingBrain


class KeywordBrain:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def plan(self, *args: object, **kwargs: object) -> Iterator[Action]:
        self.calls.append(dict(kwargs))
        yield from parse("done")


class NamedBrain:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def plan(self, lang: str, transcript: str, snap: object, history: list[str],
             notes: list[str] | None = None, conversation: object | None = None) -> Iterator[Action]:
        self.calls.append({"notes": notes, "conversation": conversation})
        yield from parse("done")


class PlainBrain:
    def __init__(self) -> None:
        self.langs: list[str] = []

    def plan(self, lang: str, transcript: str, snap: object, history: list[str]) -> Iterator[Action]:
        self.langs.append(lang)
        yield from parse("done")


def test_keyword_brain_receives_notes_and_conversation() -> None:
    brain = KeywordBrain()
    conversation = object()

    lines = list(PointingBrain(brain, "highlight").plan(
        "en", "where is it", None, [], notes=["note"], conversation=conversation))

    assert [line.verb for line in lines] == ["done"]
    assert brain.calls == [{"notes": ["note"], "conversation": conversation}]


def test_keyword_brain_receives_notes_without_conversation() -> None:
    brain = KeywordBrain()

    list(PointingBrain(brain, "highlight").plan("en", "where is it", None, [], notes=["note"]))

    assert brain.calls == [{"notes": ["note"]}]


def test_named_brain_still_receives_notes_and_conversation() -> None:
    brain = NamedBrain()
    conversation = object()

    list(PointingBrain(brain, "highlight").plan(
        "en", "where is it", None, [], notes=["note"], conversation=conversation))

    assert brain.calls == [{"notes": ["note"], "conversation": conversation}]


def test_brain_without_context_is_not_given_extra_keywords() -> None:
    brain = PlainBrain()

    list(PointingBrain(brain, "highlight").plan("en", "where is it", None, []))

    assert brain.langs == ["en"]


def test_a_pointing_brain_forwards_attribute_writes_to_the_brain_it_wraps() -> None:
    brain = NamedBrain()

    pointing = PointingBrain(brain, "highlight")
    pointing.tier = "thinking"
    pointing.vault = "the vault"

    assert brain.tier == "thinking" and brain.vault == "the vault"


def test_a_pointing_brain_forwards_the_tier_it_is_given() -> None:
    brain = KeywordBrain()

    list(PointingBrain(brain, "highlight").plan("en", "where is it", None, [], tier="thinking"))

    assert brain.calls == [{"tier": "thinking"}]
