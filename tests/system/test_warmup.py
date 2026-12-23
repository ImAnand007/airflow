from __future__ import annotations

from runtime import apps, lang, pointwords, warmup


class Rules:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def commands(self, code: str) -> None:
        self.asked.append(code)


def test_a_start_takes_every_step_in_order_although_one_fails() -> None:
    taken: list[str] = []

    def broken() -> None:
        taken.append("broken")
        raise OSError("gone")

    warmup.start([lambda: taken.append("first"), broken, lambda: taken.append("last")]).join(5)

    assert taken == ["first", "broken", "last"]


def test_the_rules_of_every_language_the_apps_and_the_reader_of_words_are_made_ready() -> None:
    rules = Rules()
    *languages, installed_apps, words = warmup.steps_for(rules)
    for step in languages:
        step()

    assert rules.asked == lang.available() and {"es", "en"} <= set(rules.asked)
    assert (installed_apps, words) == (apps.index, pointwords.warm)


def test_the_word_that_asks_the_rules_is_no_command_in_any_language() -> None:
    from runtime.fast import Router

    assert not any(Router().understood(warmup.A_WORD, code) for code in lang.available())
