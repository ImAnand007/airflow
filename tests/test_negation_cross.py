import pytest

from runtime import negation


@pytest.mark.parametrize("text", [
    "I shouldn’t open Safari and open Notes",
    "I shouldn't open Safari and open Notes",
    "I shouldnt open Safari and open Notes",
    "I shouldn t open Safari and open Notes",
    "I couldn’t open Safari",
    "I couldn't open Safari",
    "I couldnt open Safari",
    "I mustn’t open Safari",
    "I needn’t open Safari",
    "I haven’t opened Safari",
    "I haven't opened Safari",
    "I haven’t opened Safari and open Notes",
    "I didn’t open Safari",
    "I don’t want to open Safari",
    "I can’t open Safari",
    "I won’t open Safari",
    "I wouldn’t open Safari",
])
def test_negative_contractions_hold_english_commands(text: str) -> None:
    """Curly apostrophes, dropped apostrophes and split contractions all negate."""
    assert negation.guard(text, "en").holds
    assert negation.should_wait(text, "en")


@pytest.mark.parametrize("text", [
    "I shouldn’t delete the note",
    "I shouldnt delete the note",
    "I couldn’t send the message",
    "I didn't pay the bill",
    "I haven't shared the password",
    "I wouldn’t open Terminal",
])
def test_new_negative_contractions_keep_the_danger_reply(text: str) -> None:
    """A negated risky action is still marked as dangerous."""
    held = negation.guard(text, "en")

    assert held.holds and held.is_dangerous and held.reply


@pytest.mark.parametrize(("text", "code"), [
    ("I shouldn’t open Safari and open Notes", "es"),
    ("I shouldn’t delete the note", "es"),
    ("nunca borres la nota", "en"),
    ("tampoco abras Safari", "en"),
    ("jamás pagues la factura", "en"),
    ("no, open Safari", "es"),
])
def test_mixed_language_negation_uses_both_language_packs(text: str, code: str) -> None:
    """A wrong language code does not hide a clear negation or correction."""
    assert negation.guard(text, code).holds or negation.guard(text, code).corrected


@pytest.mark.parametrize(("text", "code"), [
    ("abrí un documento", "es"),
    ("abrí un documento y abrí Notes", "es"),
    ("un día abrí Safari", "es"),
    ("un archivo", "es"),
    ("abrí un documento", "en"),
    ("open Safari", "en"),
    ("open Safari and open Notes", "en"),
    ("I should open Safari and open Notes", "en"),
    ("I could open Safari and open Notes", "en"),
    ("I can open Safari and open Notes", "en"),
    ("play Nothing Else Matters", "en"),
    ("open a document", "es"),
])
def test_positive_commands_and_the_spanish_article_un_are_not_held(text: str, code: str) -> None:
    """Ordinary positives and the article un are not mistaken for negation."""
    held = negation.guard(text, code)

    assert not held.holds and not held.corrected
    assert not negation.should_wait(text, code)


def test_negative_dictation_waits_for_the_final_transcript_in_either_language() -> None:
    text = "escribí no tengo tiempo"
    for code in ("es", "en"):
        assert negation.should_wait(text, code)
        result = negation.guard(text, code)
        assert not result.holds and not result.corrected
