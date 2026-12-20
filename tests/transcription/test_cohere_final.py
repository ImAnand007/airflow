import pytest

from .test_cohere_backend import HOP_MS, ScriptedCohere, feed, heard


@pytest.mark.parametrize("prefix", [[], [("open", 0.9)]])
def test_finish_at_a_hop_boundary_returns_every_word_without_decoding_twice(prefix: list[tuple[str, float]]) -> None:
    backend = ScriptedCohere(hop_ms=HOP_MS)
    final_words = prefix + [("nothing", 0.8)]
    backend.results = [heard(prefix), heard(final_words)] if prefix else [heard(final_words)]
    backend.language_requests.clear()
    stream = backend.stream()
    count = len(backend.results)

    partial = feed(stream, count)[-1]
    final = stream.finish()

    assert partial.words == [list(word) for word in prefix]
    assert final.text == " ".join(word for word, _ in final_words)
    assert final.words == [list(word) for word in final_words]
    assert stream.finish() == final
    assert len(backend.language_requests) == count
