from __future__ import annotations

from runtime import preferences, speak
from runtime.speak import Announcer, Speech, SpeechChoice


class FakeSpeaker:
    def __init__(self) -> None:
        self.said: list[tuple[str, str]] = []
        self.stop_calls = 0

    def say(self, text: str, language: str) -> None:
        self.said.append((text, language))

    def stop(self) -> None:
        self.stop_calls += 1


def choice(is_enabled: bool = True) -> SpeechChoice:
    return SpeechChoice(is_enabled=lambda: is_enabled)


def live_choice() -> SpeechChoice:
    return SpeechChoice(is_enabled=preferences.speak_replies)


def test_a_short_reply_is_spoken_in_the_given_language() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())

    spoken = announcer.answer("Listo, abrí Safari", "es-AR")

    assert spoken is True
    assert speaker.said == [("Listo, abrí Safari", "es-AR")]


def test_markup_is_stripped_before_speaking() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())

    announcer.answer("# Resultado\n\n**Safari** abierto: [tocá acá](https://example.com)", "es-AR")

    assert speaker.said == [("Resultado Safari abierto: tocá acá", "es-AR")]


def test_a_code_fence_is_not_spoken() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())

    announcer.answer("Mirá:\n```\nprint('hola')\n```\nlisto", "es-AR")

    assert speaker.said == [("Mirá: listo", "es-AR")]


def test_a_reply_longer_than_the_limit_is_cut_at_a_word() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(max_characters=12), choice())

    announcer.answer("uno dos tres cuatro cinco", "es-AR")

    assert speaker.said == [("uno dos tres", "es-AR")]


def test_a_reply_that_is_only_a_url_is_not_spoken() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())

    spoken = announcer.answer("https://example.com/path", "en-US")

    assert spoken is False
    assert speaker.said == []


def test_a_table_of_numbers_is_not_spoken() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())

    spoken = announcer.answer("12 | 34 | 56\n78 | 90 | 12", "en-US")

    assert spoken is False
    assert speaker.said == []


def test_an_empty_reply_is_not_spoken() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())

    assert announcer.answer("   ", "en-US") is False
    assert speaker.said == []


def test_nothing_is_spoken_while_the_microphone_captures_a_command() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())
    announcer.set_capturing(True)

    spoken = announcer.answer("Listo", "es-AR")

    assert spoken is False
    assert speaker.said == []


def test_a_reply_is_spoken_while_capturing_when_the_settings_allow_it() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(speaks_while_capturing=True), choice())
    announcer.set_capturing(True)

    spoken = announcer.answer("Listo", "es-AR")

    assert spoken is True
    assert speaker.said == [("Listo", "es-AR")]


def test_nothing_is_spoken_when_the_feature_is_off() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(enabled=False), choice())

    spoken = announcer.answer("Listo", "es-AR")

    assert spoken is False
    assert speaker.said == []


def test_hush_stops_the_speaker() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())

    announcer.hush()

    assert speaker.stop_calls == 1


def test_the_settings_come_from_the_fast_file() -> None:
    assert speak.settings() == Speech(enabled=True, max_characters=220, rate=0.5, speaks_while_capturing=False)


def test_the_persons_choice_turns_speaking_off(tmp_path) -> None:
    preferences.reset()
    preferences.save(preferences.Preferences(speak_replies=False), str(tmp_path / "settings.json"))
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), live_choice())

    spoken = announcer.answer("Listo", "es-AR")

    assert spoken is False
    assert speaker.said == []


def test_turning_speaking_back_on_speaks_the_next_reply(tmp_path) -> None:
    settings_path = str(tmp_path / "settings.json")
    preferences.reset()
    preferences.save(preferences.Preferences(speak_replies=False), settings_path)
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, speak.settings(), live_choice())
    preferences.save(preferences.Preferences(speak_replies=True), settings_path)

    spoken = announcer.answer("Listo", "es-AR")

    assert spoken is True
    assert speaker.said == [("Listo", "es-AR")]


def test_turning_speaking_off_while_a_reply_is_spoken_stops_it(tmp_path) -> None:
    settings_path = str(tmp_path / "settings.json")
    preferences.reset()
    preferences.save(preferences.Preferences(speak_replies=True), settings_path)
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), live_choice())
    announcer.answer("Listo", "es-AR")
    preferences.save(preferences.Preferences(speak_replies=False), settings_path)

    announcer.hush_if_disabled()

    assert speaker.stop_calls == 1


def test_hush_if_disabled_leaves_the_speaker_alone_while_speaking_stays_on() -> None:
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), choice())

    announcer.hush_if_disabled()

    assert speaker.stop_calls == 0


def test_speaking_is_on_until_the_person_chooses(tmp_path) -> None:
    preferences.reset()
    preferences.load(str(tmp_path / "missing.json"))
    speaker = FakeSpeaker()
    announcer = Announcer(speaker, Speech(), live_choice())

    announcer.answer("Listo", "es-AR")

    assert speaker.said == [("Listo", "es-AR")]
