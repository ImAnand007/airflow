from __future__ import annotations

from training.eval_voices import (LabelledBackend, Utterance, count_phrase, hot_phrases, inserted_hot_words,
                                  read_index, read_screen_labels, sample, speaker_error_rates, speaker_of, summarize)


def utterances_of(speaker: str, sex: str, count: int) -> list[Utterance]:
    return [Utterance(f"{speaker}_{index:03d}", f"frase {index}", speaker, sex) for index in range(count)]


def row(file_id: str, said: str, heard: str) -> dict:
    return {"id": file_id, "said": said, "heard": heard, "edits": 0}


def test_the_speaker_is_the_first_two_parts_of_a_file_id():
    assert speaker_of("arf_05679_01463815283") == "arf_05679"


def test_both_indexes_are_read_with_the_speaker_and_sex(tmp_path):
    (tmp_path / "line_index_female.tsv").write_text("arf_1_9\tHola che\n", encoding="utf-8")
    (tmp_path / "line_index_male.tsv").write_text("arm_2_8\tChau\n\n", encoding="utf-8")

    assert read_index(str(tmp_path)) == [Utterance("arf_1_9", "Hola che", "arf_1", "female"),
                                         Utterance("arm_2_8", "Chau", "arm_2", "male")]


def test_the_sample_takes_the_same_number_of_each_speaker_every_time():
    corpus = utterances_of("arf_1", "female", 20) + utterances_of("arm_2", "male", 3)

    first, second = sample(corpus, 5, seed=61), sample(list(reversed(corpus)), 5, seed=61)

    assert first == second
    assert [utterance.speaker for utterance in first].count("arf_1") == 5
    assert [utterance.speaker for utterance in first].count("arm_2") == 3


def test_a_phrase_is_counted_only_with_its_words_in_a_row():
    assert count_phrase(["abri", "google", "maps", "y", "google"], ("google", "maps")) == 1


def test_a_hot_word_the_reference_does_not_have_is_an_insertion():
    phrases = hot_phrases(["Abuelos", "abrí", "Google Maps"])

    assert inserted_hot_words("busca vuelos", "busca abuelos", phrases) == ["abuelos"]
    assert inserted_hot_words("abrí google maps", "abri google maps", phrases) == []


def test_each_speaker_gets_words_wrong_over_words_said():
    rows = [row("a1", "hola che", "hola"), row("a2", "uno dos", "uno dos"), row("b1", "tres", "tres")]

    rates = speaker_error_rates(rows, {"a1": "a", "a2": "a", "b1": "b"})

    assert rates == {"a": 0.25, "b": 0.0}


def test_the_summary_names_the_worst_speaker_and_counts_insertions_per_thousand_words():
    utterances = [Utterance("a1", "hola che", "a", "female"), Utterance("b1", "busca vuelos", "b", "male")]
    result = {"recordings": 2, "words": 4, "wer": 0.25, "update_ms": {"median": 40.0, "p90": 60.0, "n": 2},
              "rows": [row("a1", "hola che", "hola che"), row("b1", "busca vuelos", "busca abuelos")]}

    summary = summarize(result, utterances, hot_phrases(["abuelos"]))

    assert summary["worst_speaker"] == "b" and summary["worst_speaker_wer"] == 0.5
    assert summary["median_speaker_wer"] == 0.25
    assert summary["wer_by_sex"] == {"female": 0.0, "male": 0.5}
    assert summary["inserted_hot_words"] == 1 and summary["inserted_per_thousand_words"] == 250.0


class PreferringStream:
    def __init__(self):
        self.preferred: list[list[str]] = []

    def prefer(self, words: list[str]) -> None:
        self.preferred.append(words)


class StreamingBackend:
    def stream(self) -> PreferringStream:
        return PreferringStream()


def test_every_stream_of_a_labelled_backend_gets_the_labels():
    stream = LabelledBackend(StreamingBackend(), ("Bariloche", "Nueva nota")).stream()

    assert stream.preferred == [["Bariloche", "Nueva nota"]]


def test_the_made_up_window_has_labels():
    assert "Nueva nota" in read_screen_labels()
