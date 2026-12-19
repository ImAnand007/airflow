import re

import pytest

from runtime import routing
from runtime.fast import Router, _near
from runtime.pack import PackSource, _Pack
from runtime.verbindex import VerbIndex


def _fake_controls() -> routing.Phrases:
    return routing.Phrases(
        polite=(), press=(), press_with_button=(),
        button=frozenset(), close=frozenset(), close_labels=frozenset(),
        play=frozenset(), play_labels=frozenset(),
        same=frozenset(), fullscreen=frozenset(), game=re.compile(r"(?!)"),
    )


def _fake_pack(data: dict[str, object]) -> _Pack:
    source = PackSource(data=data, scroll={}, controls=_fake_controls(), expand_folder=lambda path: path)
    return _Pack("xx", source)


def _linear_direct(
    verbs: list[tuple[tuple[str, ...], str]],
    tokens: list[str],
    start: int,
) -> tuple[int, str] | None:
    return next(((len(phrase), intent) for phrase, intent in verbs
                 if tuple(tokens[start:start + len(phrase)]) == phrase), None)


def _linear_starts(
    verbs: list[tuple[tuple[str, ...], str]],
    tokens: list[str],
    start: int,
    end: int,
) -> bool:
    return any(start + len(phrase) <= end and tuple(tokens[start:start + len(phrase)]) == phrase
               for phrase, _ in verbs)


def _linear_verb(pack: _Pack, tokens: list[str], start: int) -> tuple[str, int]:
    direct = _linear_direct(pack.verbs, tokens, start)
    candidates = [candidate for candidate in
                  (direct, Router._open_request(pack, tokens, start), Router._wanted_open(pack, tokens, start))
                  if candidate is not None]
    if not candidates:
        return "none", 0
    length, intent = max(candidates, key=lambda candidate: candidate[0])
    return intent, length


def _linear_video(pack: _Pack, tokens: list[str]) -> bool:
    return any(tuple(tokens[index:index + len(phrase)]) == phrase
               for phrase in pack.video_prefixes
               for index in range(len(tokens) - len(phrase) + 1))


def test_verb_index_preserves_the_given_phrase_order_for_equal_first_words() -> None:
    verbs = [
        (("open",), "open"),
        (("launch",), "other"),
        (("open",), "search"),
        (("can", "you", "open"), "open"),
    ]
    index = VerbIndex(verbs)

    assert index.find(["open"], 0) == (1, "open")
    assert index.find(["can", "you", "open"], 0) == (3, "open")
    assert index.find(["launch"], 0) == (1, "other")
    assert index.find(["can", "you"], 0) is None
    assert index.starts_within(["can", "you", "open"], 0, 3)
    assert not index.starts_within(["can", "you", "open"], 0, 2)


def test_pack_builds_the_verb_index_after_media_verbs_are_added_and_sorted() -> None:
    pack = _fake_pack({
        "verbs": {"open": ["open", "go"], "search": ["search", "go now"]},
        "media_verbs": ["put", "go right now"],
        "video_prefixes": ["a video of", "video"],
    })

    assert pack.verb_index.find(["go", "now"], 0) == (2, "search")
    assert pack.verb_index.find(["go", "right", "now"], 0) == (3, "other")
    assert pack.verb_index.find(["go"], 0) == (1, "open")
    assert pack.verb_index.find(["put"], 0) == (1, "other")
    assert pack.video_prefix_index.occurs_in(["watch", "a", "video", "of", "cats"])


def test_indexed_matching_matches_linear_scan_on_a_fake_pack() -> None:
    pack = _fake_pack({
        "verbs": {
            "open": ["open", "open up", "can you open", "go to"],
            "search": ["search", "search for", "find", "open"],
            "other": ["put"],
        },
        "media_verbs": ["play", "search for"],
        "video_prefixes": ["a video of", "video", "a video", "video on youtube about"],
    })
    token_lists = [
        [], ["open"], ["open", "up"], ["can", "you", "open", "notes"],
        ["please", "search", "for", "cats"], ["find", "a", "video", "about", "dogs"],
        ["watch", "a", "video", "of", "cats"], ["watch", "a", "video"],
        ["say", "video", "on", "youtube", "about", "x"], ["put", "it", "there"],
        ["go", "to"], ["go"], ["unknown", "open", "up"],
    ]

    for tokens in token_lists:
        assert pack.video_prefix_index.occurs_in(tokens) == _linear_video(pack, tokens)
        assert Router._is_video_clause(pack, tokens) == _linear_video(pack, tokens)

        for start in range(len(tokens) + 1):
            assert pack.verb_index.find(tokens, start) == _linear_direct(pack.verbs, tokens, start)
            assert Router._verb(pack, tokens, start) == _linear_verb(pack, tokens, start)

            for end in range(start, len(tokens) + 1):
                assert pack.verb_index.starts_within(tokens, start, end) == _linear_starts(
                    pack.verbs, tokens, start, end)
                assert Router._starts_verb(pack, tokens, start, end) == _linear_starts(
                    pack.verbs, tokens, start, end)


@pytest.mark.parametrize("code", ["en", "es"])
def test_indexed_matching_matches_linear_scan_for_real_language_packs(code: str) -> None:
    pack = Router().pack(code)
    token_lists: list[list[str]] = [[], ["no", "verb"], ["video"]]
    for phrase, _ in pack.verbs:
        token_lists.append(list(phrase))
        token_lists.append(["please", *phrase, "now"])
    for phrase in pack.video_prefixes:
        token_lists.append(list(phrase))
        token_lists.append(["watch", *phrase, "please"])
        token_lists.append(["watch", *phrase[:-1]])

    for tokens in token_lists:
        assert pack.video_prefix_index.occurs_in(tokens) == _linear_video(pack, tokens)
        assert Router._is_video_clause(pack, tokens) == _linear_video(pack, tokens)

        for start in range(len(tokens) + 1):
            assert pack.verb_index.find(tokens, start) == _linear_direct(pack.verbs, tokens, start)
            assert Router._verb(pack, tokens, start) == _linear_verb(pack, tokens, start)
            assert Router._starts_verb(pack, tokens, start, len(tokens)) == _linear_starts(
                pack.verbs, tokens, start, len(tokens))


def test_fuzzy_fallback_matches_the_linear_single_word_scan() -> None:
    verbs = [
        (("abri",), "open"),
        (("abrime",), "open"),
        (("abri",), "search"),
        (("abrir",), "open"),
    ]
    index = VerbIndex(verbs)

    for token in ("abr", "habri", "abrime", "brime", "abri", "danza"):
        expected = next((intent for phrase, intent in verbs
                         if len(phrase) == 1 and _near(token, phrase[0])), None)
        assert index.find_near(token, _near) == expected


def test_clauses_uses_the_fuzzy_fallback_from_the_pack_index() -> None:
    clauses = Router().clauses("habrí Safari", "es")

    assert clauses[0][:2] == ("open", 1)
