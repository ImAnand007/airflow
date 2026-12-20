from __future__ import annotations

import transcription.langid as langid


def test_empty_text_returns_the_explicit_default() -> None:
    assert langid.detect("", ["en", "es"], default="es") == "es"
    assert langid.detect("   ", ["en", "es"], default="en") == "en"


def test_text_without_recognizable_words_returns_the_explicit_default() -> None:
    assert langid.detect("xyzzy plugh", ["en", "es"], default="en") == "en"


def test_empty_text_keeps_a_default_outside_the_candidates() -> None:
    assert langid.detect("", ["en", "es"], default="fr") == "fr"


def test_a_tie_never_returns_a_language_outside_the_candidates() -> None:
    result = langid.detect("a", ["en", "es"], default="fr")

    assert result in {"en", "es"}


def test_a_tie_keeps_the_default_when_it_is_one_of_the_tied_candidates() -> None:
    assert langid.detect("a", ["en", "es"], default="es") == "es"


def test_a_command_verb_outranks_ambiguous_filler_words() -> None:
    assert langid.detect("please okay abrí", ["en", "es"]) == "es"


def test_an_english_command_is_detected_from_its_verb() -> None:
    assert langid.detect("open the notes", ["en", "es"]) == "en"


def test_a_spanish_command_is_detected_from_its_verb() -> None:
    assert langid.detect("abrí la carpeta", ["en", "es"]) == "es"


def test_accents_and_case_fold_before_matching() -> None:
    assert langid.detect("ABRÍ", ["en", "es"]) == "es"


def test_detection_returns_an_installed_language_for_the_whole_candidate_set() -> None:
    languages = langid.available()

    assert langid.detect("abrí la carpeta", languages) in languages
    assert langid.detect("open the notes", languages) in languages


def test_repeated_detection_reuses_the_cached_word_index() -> None:
    langid.detect("abrí la carpeta", ["es"])
    first = langid._index("es")

    langid.detect("abrí la carpeta", ["es"])

    assert langid._index("es") is first


def test_a_negator_is_a_language_signal_when_every_other_word_is_unknown() -> None:
    assert langid.detect("Nie Zulu", ["en", "sk"], default="en") == "sk"
    assert langid.detect("Браво не Зулу", ["en", "uk"], default="en") == "uk"


def test_a_negator_cannot_override_a_recognized_dictation_verb() -> None:
    assert langid.detect("Type nie", ["en", "sk"], default="en") == "en"
    assert langid.detect("Nie Zulu", ["en", "es"], default="en") == "en"
