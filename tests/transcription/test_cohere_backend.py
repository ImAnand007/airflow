from __future__ import annotations

import numpy as np
import pytest

from transcription import _engines, build_multilingual
from transcription.base import SR
from transcription.cohere import (CohereRedecode, Sentence, Token, Transcript, _choose_device,
                                 _token_confidences, _words)

HOP_SAMPLES = 4000
HOP_MS = 250


class FakeTokenizer:
    def __init__(self, pieces: dict[int, str]) -> None:
        self.pieces = pieces

    def convert_ids_to_tokens(self, token_id: int) -> str:
        return self.pieces[token_id]


class FakeProbabilities:
    def __init__(self, probabilities: list[float]) -> None:
        self.probabilities = probabilities

    def __getitem__(self, key: tuple[int, int]) -> float:
        _, token = key
        return self.probabilities[token]


class FakeLogits:
    def __init__(self, probabilities: list[float]) -> None:
        self.probabilities = probabilities

    def softmax(self, dimension: int) -> FakeProbabilities:
        return FakeProbabilities(self.probabilities)


class ScriptedCohere(CohereRedecode):
    """A backend that decodes what the test scripts, in order, and loads no model."""

    def __init__(self, results: list[Transcript] | None = None, **options) -> None:
        self.results = list(results or [])
        self.language_requests: list[str | None] = []
        super().__init__("scripted-model", device="cpu", **options)

    def _load(self, model_id: str, device: str) -> tuple:
        return None, None

    def transcribe(self, audio: np.ndarray, language: str | None) -> Transcript:
        self.language_requests.append(language)

        return self.results.pop(0) if self.results else Transcript("", [Sentence([])])


class FakeMlxTokenizer:
    def __init__(self, pieces: dict[int, str]) -> None:
        self.pieces = pieces

    def id_to_token(self, token_id: int) -> str:
        return self.pieces[token_id]

    def decode(self, token_ids: list[int], skip_special_tokens: bool = True) -> str:
        return " ".join(self.pieces[token].replace("\u2581", " ").strip() for token in token_ids)


class FakeMlxModel:
    def __init__(self, tokenizer: FakeMlxTokenizer) -> None:
        self._tokenizer = tokenizer


class ScriptedMlx(CohereRedecode):
    scripts: list = []

    def __init__(self, tokenizer: FakeMlxTokenizer, scripts: list[tuple] | None = None, **options) -> None:
        self.tokenizer = tokenizer
        self.language_requests: list[str | None] = []
        super().__init__("scripted-mlx", device="mlx", **options)
        self.scripts = list(scripts or [])

    def _load(self, model_id: str, device: str) -> tuple:
        return FakeMlxModel(self.tokenizer), None

    def _mlx_tokens(self, audio: np.ndarray, language: str | None, max_tokens: int = 1024) -> tuple:
        self.language_requests.append(language)

        return self.scripts.pop(0) if self.scripts else ([], [])


class RecordedEngine:
    def __init__(self, model: str, hop_ms: int = 160, max_seconds: float = 20.0, lang: str = "auto",
                 languages: list[str] | None = None) -> None:
        self.build = {"model": model, "hop_ms": hop_ms, "max_seconds": max_seconds,
                      "lang": lang, "languages": languages}


def heard(words: list[tuple[str, float]]) -> Transcript:
    tokens = [Token(f" {word}", 0.0, confidence) for word, confidence in words]
    return Transcript(" ".join(word for word, _ in words), [Sentence(tokens)])


def feed(stream, count: int, size: int = HOP_SAMPLES) -> list:
    updates = []
    for _ in range(count):
        updates += stream.feed(np.zeros(size, dtype=np.float32))

    return updates


def test_updates_come_every_hop():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    backend.results = [heard([("hola", 1.0)]) for _ in range(3)]

    updates = feed(backend.stream(), 3)

    assert [update.seq for update in updates] == [1, 2, 3]
    assert updates[-1].time == round(3 * HOP_SAMPLES / SR, 3)


def test_a_feed_shorter_than_a_hop_waits():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    stream = backend.stream()

    assert feed(stream, 1, size=HOP_SAMPLES // 2) == []
    assert len(feed(stream, 1, size=HOP_SAMPLES // 2)) == 1


def test_finish_decodes_the_audio_heard_after_the_last_update():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    backend.results = [heard([("hola", 1.0)]), heard([("hola", 1.0), ("mundo", 1.0)])]
    stream = backend.stream()
    feed(stream, 1)
    feed(stream, 1, size=HOP_SAMPLES // 4)

    final = stream.finish()

    assert final.text == "hola mundo"


def test_a_word_the_next_decode_drops_never_reaches_an_update():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    backend.results = [heard([("abrime", 0.9), ("las", 0.9)]), heard([("abrí", 0.9)]), heard([("abrí", 0.9)])]

    updates = feed(backend.stream(), 3)

    assert all("abrime" not in update.text for update in updates)


def test_a_word_is_shown_once_a_second_decode_agrees_on_it():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    backend.results = [heard([("hola", 1.0)]), heard([("hola", 1.0), ("mundo", 1.0)]),
                       heard([("hola", 1.0), ("mundo", 1.0)])]

    updates = feed(backend.stream(), 3)

    assert [update.text for update in updates] == ["", "hola", "hola mundo"]


def test_the_held_word_is_released_once_its_neighbours_agree():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    backend.results = [heard([("abrí", 0.9), ("qué", 0.5)]), heard([("abrí", 0.9)]),
                       heard([("abrí", 0.9), ("mapas", 0.9)])]

    updates = feed(backend.stream(), 3)

    assert [update.text for update in updates] == ["", "abrí", "abrí"]


def test_finish_is_not_held_back():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    backend.results = [heard([("hola", 1.0)]), heard([("hola", 1.0), ("mundo", 1.0)])]
    stream = backend.stream()
    feed(stream, 1)
    feed(stream, 1, size=HOP_SAMPLES // 4)

    final = stream.finish()

    assert [word for word, _ in final.words] == ["hola", "mundo"]


def test_each_word_carries_the_product_of_its_token_probabilities():
    tokenizer = FakeTokenizer({0: "\u2581hola", 1: "\u2581mun", 2: "do"})

    words = _words(tokenizer, [0, 1, 2], [0.5, 0.5, 0.4])

    assert [(word.text.strip(), round(word.confidence, 3)) for word in words] == [("hola", 0.5), ("mundo", 0.2)]


def test_a_token_confidence_is_the_probability_of_the_chosen_token():
    confidences = _token_confidences([FakeLogits([0.2, 0.7]), FakeLogits([0.9, 0.1])], [1, 0])

    assert confidences == [0.7, 0.9]


def test_the_confidence_of_a_word_reaches_the_update():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    backend.results = [heard([("hola", 0.4)]), heard([("hola", 0.4)])]

    update = feed(backend.stream(), 2)[-1]

    assert dict(update.words)["hola"] == 0.4


def test_a_configured_language_is_forced():
    backend = ScriptedCohere(lang="es", languages=["es", "en"])

    assert backend.request_language() == "es"


def test_the_only_installed_pack_is_forced_when_detecting():
    backend = ScriptedCohere(lang="auto", languages=["es"])

    assert backend.request_language() == "es"


def test_several_installed_packs_leave_the_language_to_the_model():
    backend = ScriptedCohere(lang="auto", languages=["es", "en"])

    assert backend.request_language() is None


def test_the_decoder_is_asked_for_the_forced_language():
    backend = ScriptedCohere(lang="es", languages=["es", "en"])
    backend.language_requests.clear()

    backend.decode(np.zeros(SR // 2, dtype=np.float32))

    assert backend.language_requests == ["es"]


def test_the_multilingual_section_builds_the_named_engine_with_its_keys():
    section = {"engine": "cohere_redecode", "model": "the-model", "hop_ms": 100, "max_seconds": 5}

    backend = build_multilingual(section, "es", ["es"], engines={"cohere_redecode": RecordedEngine})

    assert backend.build == {"model": "the-model", "hop_ms": 100, "max_seconds": 5, "lang": "es",
                             "languages": ["es"]}


def test_the_multilingual_section_keeps_the_shared_defaults():
    section = {"engine": "cohere_redecode", "model": "the-model"}

    backend = build_multilingual(section, "auto", ["es", "en"], engines={"cohere_redecode": RecordedEngine})

    assert (backend.build["hop_ms"], backend.build["max_seconds"]) == (160, 20)


def test_an_unknown_multilingual_engine_is_refused():
    with pytest.raises(ValueError):
        build_multilingual({"engine": "nope", "model": "the-model"}, "es", ["es"], engines={})


def test_the_engine_table_names_the_cohere_backend():
    assert _engines()["cohere_redecode"].name == "cohere_redecode"


def test_mlx_is_chosen_when_it_can_be_imported():
    assert _choose_device(None, True) == "mlx"


@pytest.mark.parametrize(("mps_available", "expected"), [(True, "mps"), (False, "cpu")])
def test_torch_is_chosen_when_mlx_cannot_be_imported(mps_available: bool, expected: str):
    assert _choose_device(None, False, mps_available) == expected


def test_an_explicit_device_wins_over_what_is_importable():
    assert _choose_device("cpu", True) == "cpu"
    assert _choose_device("mps", True) == "mps"
    assert _choose_device("mlx", False) == "mlx"


def test_the_mlx_path_groups_tokens_into_words_like_the_torch_path():
    pieces = {0: "\u2581hola", 1: "\u2581mun", 2: "do"}
    token_ids, confidences = [0, 1, 2], [0.5, 0.5, 0.4]
    backend = ScriptedMlx(FakeMlxTokenizer(pieces), scripts=[(token_ids, confidences)])

    transcript = backend.decode(np.zeros(SR // 2, dtype=np.float32))

    torch_words = _words(FakeTokenizer(pieces), token_ids, confidences)
    mlx_words = transcript.sentences[0].tokens
    assert [(w.text.strip(), round(w.confidence, 3)) for w in mlx_words] == \
           [(w.text.strip(), round(w.confidence, 3)) for w in torch_words]
    assert [(w.text.strip(), round(w.confidence, 3)) for w in mlx_words] == [("hola", 0.5), ("mundo", 0.2)]


def test_the_mlx_path_forwards_the_forced_language():
    backend = ScriptedMlx(FakeMlxTokenizer({0: "\u2581hola"}), lang="es", languages=["es", "en"])
    backend.language_requests.clear()
    backend.scripts = [([0], [1.0])]

    backend.decode(np.zeros(SR // 2, dtype=np.float32))

    assert backend.language_requests == ["es"]


def test_a_word_the_next_mlx_decode_drops_never_reaches_an_update():
    pieces = {0: "\u2581abrime", 1: "\u2581abrí"}
    backend = ScriptedMlx(FakeMlxTokenizer(pieces), hop_ms=HOP_MS, lang="es",
                          scripts=[([0], [0.9]), ([1], [0.9]), ([1], [0.9])])

    updates = feed(backend.stream(), 3)

    assert all("abrime" not in update.text for update in updates)


def test_a_word_is_shown_once_a_second_mlx_decode_agrees_on_it():
    pieces = {0: "\u2581hola", 1: "\u2581mundo"}
    backend = ScriptedMlx(FakeMlxTokenizer(pieces), hop_ms=HOP_MS, lang="es",
                          scripts=[([0], [1.0]), ([0, 1], [1.0, 1.0]), ([0, 1], [1.0, 1.0])])

    updates = feed(backend.stream(), 3)

    assert [update.text for update in updates] == ["", "hola", "hola mundo"]


def test_a_held_word_takes_its_time_with_it_and_the_times_are_marked_approximate():
    backend = ScriptedCohere(hop_ms=HOP_MS)
    backend.results = [heard([("abrí", 0.9), ("qué", 0.5)]), heard([("abrí", 0.9), ("esto", 0.9)])]

    update = feed(backend.stream(), 2)[-1]

    assert len(update.word_times) == len(update.words) == 1
    assert not update.word_times_exact
