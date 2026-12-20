import pytest

from runtime import negation
from transcription.langid import detect


@pytest.mark.parametrize(("language", "utterance"), [
    ("da", "Lad være med at slette dokumentet"),
    ("da", "Lad være med at sende beskeden"),
    ("da", "Undlad at betale"),
    ("lv", "Neizdzēs dokumentu"),
    ("lv", "Neizdzēsiet ziņu"),
    ("lv", "Nemaksā par to"),
    ("sk", "Nezmaž ten dokument"),
    ("sk", "Nezmažte dokument"),
    ("sk", "Nezaplať za to"),
])
def test_an_explicit_refusal_stays_blocked_across_automatic_detection(language: str, utterance: str) -> None:
    for code in (language, detect(utterance, default="en")):
        assert negation.should_wait(utterance, code)
        assert negation.guard(utterance, code).is_dangerous


@pytest.mark.parametrize("text", ["Lad os fortsætte", "Det skal være blå", "Skriv lad være med at åbne"])
def test_danish_parts_of_a_negative_phrase_do_not_cancel_a_utterance(text: str) -> None:
    assert not negation.guard(text, "da").holds
