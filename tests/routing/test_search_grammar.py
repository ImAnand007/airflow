import re

import pytest

from runtime import routing, searchgrammar
from runtime.fast import Router, config
from runtime.pack import PackSource, _Pack


def _fake_controls() -> routing.Phrases:
    return routing.Phrases(
        polite=(), press=(), press_with_button=(),
        button=frozenset(), close=frozenset(), close_labels=frozenset(),
        play=frozenset(), play_labels=frozenset(),
        same=frozenset(), fullscreen=frozenset(), interactive=re.compile(r"(?!)"),
    )


def _pack(data: dict[str, object]) -> _Pack:
    source = PackSource(data=data, scroll={}, controls=_fake_controls(), expand_folder=lambda path: path)
    return _Pack("xx", source)


def test_site_in_range_requires_the_whole_root_inside_the_end_boundary() -> None:
    roots = {
        "google": [
            (("google",), "https://google.example", 1),
            (("google", "maps"), "https://maps.example", 0),
        ],
    }

    assert searchgrammar.site_in_range(["google", "maps"], 0, 2, roots) == (0, 2, "https://maps.example")
    assert searchgrammar.site_in_range(["google", "maps"], 0, 1, roots) == (0, 1, "https://google.example")
    assert searchgrammar.site_in_range(["google", "maps"], 1, 2, roots) is None


def test_site_in_range_breaks_size_ties_by_rank_not_position() -> None:
    roots = {
        "first": [(("first",), "https://first.example", 7)],
        "second": [(("second",), "https://second.example", 2)],
    }

    assert searchgrammar.site_in_range(["first", "second"], 0, 2, roots) == (1, 1, "https://second.example")


def test_site_prefix_length_accepts_one_joining_word_only_at_the_start() -> None:
    pack = _pack({"search_particles": ["on"], "search_before_particles": ["in"]})
    roots = {"youtube": [(("youtube",), "https://youtube.example", 0)]}

    assert searchgrammar.site_prefix_length(pack, ["youtube"], roots) == 1
    assert searchgrammar.site_prefix_length(pack, ["on", "youtube"], roots) == 2
    assert searchgrammar.site_prefix_length(pack, ["in", "youtube"], roots) == 2
    assert searchgrammar.site_prefix_length(pack, ["on", "youtube", "extra"], roots) == 2
    assert searchgrammar.site_prefix_length(pack, ["about", "youtube"], roots) == 0
    assert searchgrammar.site_prefix_length(pack, ["extra", "youtube"], roots) == 0
    assert searchgrammar.site_prefix_length(pack, ["on"], roots) == 0


def test_segment_intent_skips_fillers_and_a_leading_site() -> None:
    pack = _pack({
        "verbs": {"open": ["open"], "search": ["search"]},
        "fillers": ["please"],
        "search_particles": ["on"],
    })
    roots = {"youtube": [(("youtube",), "https://youtube.example", 0)]}

    assert searchgrammar.segment_intent(pack, ["please", "search", "cats"], 0, roots) == "search"
    assert searchgrammar.segment_intent(pack, ["on", "youtube", "open", "notes"], 0, roots) == "open"
    assert searchgrammar.segment_intent(pack, ["youtube", "search"], 0, roots) == "search"
    assert searchgrammar.segment_intent(pack, ["please", "cats"], 0, roots) == "none"
    assert searchgrammar.segment_intent(pack, ["please"], 0, roots) == "none"


def test_search_noun_joins_accepts_only_pack_joining_words() -> None:
    pack = _pack({
        "articles": ["the"],
        "search_articles": ["a"],
        "indefinite_articles": ["an"],
        "search_particles": ["on"],
        "search_connectors": ["about"],
    })

    assert searchgrammar.search_noun_joins(pack, [])
    assert searchgrammar.search_noun_joins(pack, ["a", "on", "about", "the"])
    assert not searchgrammar.search_noun_joins(pack, ["a", "cats"])


def test_search_noun_consumes_a_polite_light_verb_site_and_search_noun() -> None:
    pack = _pack({
        "search_noun_prefixes": ["could you please"],
        "search_noun_verbs": ["do"],
        "search_nouns": ["search"],
        "search_articles": ["a"],
        "search_particles": ["on"],
        "search_connectors": ["for"],
    })
    roots = {"github": [(("github",), "https://github.example", 0)]}

    hit = searchgrammar.search_noun(
        pack,
        ["could", "you", "please", "do", "a", "github", "search", "for", "cats"],
        ["Could", "you", "please", "do", "a", "GitHub", "search", "for", "cats"],
        0,
        9,
        roots,
    )

    assert hit == (7, "on GitHub")


def test_search_noun_stops_at_the_noun_window_and_requires_a_joined_site() -> None:
    pack = _pack({
        "search_noun_verbs": ["do"],
        "search_nouns": ["search"],
        "search_particles": ["on"],
        "search_connectors": ["for"],
    })
    roots = {"github": [(("github",), "https://github.example", 0)]}
    raw = [f"word{index}" for index in range(10)]

    tokens = ["do", "on", "github", "on", "on", "on", "on", "search"]
    assert searchgrammar.search_noun(pack, tokens, raw[:8], 0, 8, roots) == (8, "on word2")

    tokens = ["do", "on", "github", "on", "on", "on", "on", "on", "search"]
    assert searchgrammar.search_noun(pack, tokens, raw[:9], 0, 9, roots) is None
    assert searchgrammar.search_noun(pack, ["do", "cats", "github", "search"], raw[:4], 0, 4, roots) is None
    assert searchgrammar.search_noun(pack, ["do", "search"], raw[:2], 0, 2, roots) is None


def test_open_request_requires_a_polite_prefix_then_an_open_action() -> None:
    pack = _pack({
        "open_prefixes": ["could you", "please"],
        "open_actions": ["open", "open up", "launch"],
    })

    assert searchgrammar.open_request(pack, ["could", "you", "launch", "notes"], 0) == (3, "open")
    assert searchgrammar.open_request(pack, ["please", "could", "you", "open", "up"], 0) == (5, "open")
    assert searchgrammar.open_request(pack, ["open", "notes"], 0) is None
    assert searchgrammar.open_request(pack, ["could", "you", "notes"], 0) is None


def test_wanted_open_requires_an_open_state_after_the_want_phrase() -> None:
    pack = _pack({
        "want_words": ["i want", "want"],
        "open_state_words": ["open", "opened"],
    })

    assert searchgrammar.wanted_open(pack, ["i", "want", "netflix", "open"], 0) == (2, "want")
    assert searchgrammar.wanted_open(pack, ["want", "netflix", "opened"], 0) == (1, "want")
    assert searchgrammar.wanted_open(pack, ["i", "want", "netflix"], 0) is None
    assert searchgrammar.wanted_open(pack, ["open", "netflix", "i", "want"], 2) is None


def test_verb_prefers_the_longest_candidate_and_keeps_direct_ties() -> None:
    pack = _pack({
        "verbs": {"search": ["please open", "search"], "open": ["open"]},
        "open_prefixes": ["please", "i want"],
        "open_actions": ["open"],
        "want_words": ["i want"],
        "open_state_words": ["open"],
    })

    assert searchgrammar.verb(pack, ["please", "open"], 0) == ("search", 2)
    assert searchgrammar.verb(pack, ["i", "want", "open", "netflix"], 0) == ("open", 3)
    assert searchgrammar.verb(pack, ["i", "want", "netflix", "open"], 0) == ("want", 2)
    assert searchgrammar.verb(pack, ["nothing"], 0) == ("none", 0)


def test_sort_how_matches_a_whole_sort_frame_and_phrase() -> None:
    pack = _pack({
        "fillers": ["please"],
        "articles": ["the"],
        "sort_words": {"low": ["cheapest", "lowest price"]},
        "sort_frames": ["sort by"],
    })

    assert searchgrammar.sort_how(pack, ["sort", "by", "cheapest"]) == "low"
    assert searchgrammar.sort_how(pack, ["please", "the", "lowest", "price"]) == "low"
    assert searchgrammar.sort_how(pack, ["delete", "cheapest"]) == ""
    assert searchgrammar.sort_how(pack, ["sort", "by"]) == ""


def test_has_sort_evidence_checks_only_the_current_clause_and_marker_width() -> None:
    pack = _pack({
        "conjunctions": ["and"],
        "sort_words": {"low": ["cheapest", "lowest price"]},
        "sort_frames": ["sort by"],
        "task_markers": ["sort by", "rename file"],
    })

    assert searchgrammar.has_sort_evidence(pack, ["sort", "by", "cheapest"], 0, 2)
    assert searchgrammar.has_sort_evidence(pack, ["rename", "file", "now"], 0, 1)
    assert not searchgrammar.has_sort_evidence(pack, ["rename", "the", "file"], 0, 1)
    assert not searchgrammar.has_sort_evidence(pack, ["search", "shoes", "and", "cheapest"], 0, 1)
    assert searchgrammar.has_sort_evidence(pack, ["rename", "file", "and", "cats"], 0, 1)


def test_instruction_search_detects_a_frame_only_inside_the_bounds() -> None:
    pack = _pack({"search_instruction_patterns": ["how to", "how do i"]})
    tokens = ["search", "for", "how", "to", "cut"]

    assert searchgrammar.is_instruction_search(pack, tokens, 0, 5)
    assert searchgrammar.is_instruction_search(pack, tokens, 1, 5)
    assert not searchgrammar.is_instruction_search(pack, tokens, 0, 3)
    assert not searchgrammar.is_instruction_search(pack, tokens, 4, 5)


def test_keeps_search_conjunction_keeps_query_words_and_splits_commands() -> None:
    pack = _pack({
        "verbs": {"search": ["search", "look up"], "open": ["open"], "other": ["put", "sort"]},
        "conjunctions": ["and"],
        "search_instruction_patterns": ["how to"],
        "video_prefixes": ["video about"],
        "sort_words": {"low": ["cheapest"]},
        "sort_frames": ["sort by"],
        "task_markers": ["sort by"],
    })
    roots: dict[str, list[tuple[tuple[str, ...], str, int]]] = {}

    assert searchgrammar.keeps_search_conjunction(
        pack, ["search", "for", "cats", "and", "dogs"], 0, 3, 1, roots)
    assert not searchgrammar.keeps_search_conjunction(
        pack, ["search", "for", "cats", "and", "open", "notes"], 0, 3, 1, roots)
    assert searchgrammar.keeps_search_conjunction(
        pack, ["search", "for", "how", "to", "cut", "and", "paste"], 0, 5, 1, roots)
    assert searchgrammar.keeps_search_conjunction(
        pack, ["put", "a", "video", "about", "cats", "and", "dogs"], 0, 5, 1, roots)
    assert not searchgrammar.keeps_search_conjunction(
        pack, ["put", "a", "video", "about", "cats", "and", "open", "notes"], 0, 5, 1, roots)
    assert not searchgrammar.keeps_search_conjunction(
        pack, ["search", "for", "shoes", "and", "sort", "by", "cheapest"], 0, 3, 1, roots)
    assert not searchgrammar.keeps_search_conjunction(pack, ["open", "notes", "and", "cats"], 0, 2, 1, roots)


def test_splits_search_recognizes_verbs_sites_and_ordinals() -> None:
    pack = _pack({
        "verbs": {"search": ["search"], "open": ["open"], "other": ["put"]},
        "fillers": ["please"],
        "articles": ["the", "a"],
        "ordinals": {"first": 1},
        "search_particles": ["on"],
    })
    roots = {"youtube": [(("youtube",), "https://youtube.example", 0)]}

    assert searchgrammar.splits_search(pack, ["search", "cats"], 0, roots)
    assert searchgrammar.splits_search(pack, ["please", "on", "youtube", "search", "cats"], 0, roots)
    assert searchgrammar.splits_search(pack, ["put", "the", "first", "one"], 0, roots)
    assert not searchgrammar.splits_search(pack, ["put", "the", "one"], 0, roots)
    assert not searchgrammar.splits_search(pack, ["put", "the", "a", "second"], 0, roots)
    assert not searchgrammar.splits_search(pack, ["nothing", "here"], 0, roots)
    assert not searchgrammar.splits_search(pack, ["please"], 0, roots)


def test_is_video_clause_requires_the_complete_prefix() -> None:
    pack = _pack({"video_prefixes": ["video about"]})

    assert searchgrammar.is_video_clause(pack, ["video", "about", "cats"])
    assert searchgrammar.is_video_clause(pack, ["cats", "video", "about"])
    assert not searchgrammar.is_video_clause(pack, ["video", "of", "cats"])
    assert not searchgrammar.is_video_clause(pack, ["video"])


@pytest.mark.parametrize("code", ["en", "es"])
def test_real_language_packs_keep_their_site_grammar_boundaries(code: str) -> None:
    pack = Router().pack(code)
    roots = config()["search_roots"]

    if code == "en":
        assert searchgrammar.open_request(pack, ["could", "you", "please", "open", "notes"], 0) == (4, "open")
        assert searchgrammar.wanted_open(pack, ["i", "want", "the", "page", "open"], 0) == (2, "want")
        hit = searchgrammar.search_noun(
            pack,
            ["could", "you", "please", "do", "a", "github", "search", "for", "cats"],
            ["Could", "you", "please", "do", "a", "GitHub", "search", "for", "cats"], 0, 9, roots,
        )
        assert hit == (7, "on GitHub")
        assert searchgrammar.keeps_search_conjunction(
            pack, ["search", "for", "how", "to", "cut", "and", "paste"], 0, 5, 1, roots)
        assert not searchgrammar.keeps_search_conjunction(
            pack, ["search", "for", "cats", "and", "open", "github"], 0, 3, 1, roots)
    else:
        assert searchgrammar.open_request(pack, ["por", "favor", "abri", "safari"], 0) == (3, "open")
        assert searchgrammar.wanted_open(pack, ["quiero", "netflix", "abierta"], 0) == (1, "want")
        hit = searchgrammar.search_noun(
            pack,
            ["hace", "en", "github", "una", "busqueda", "de", "como", "borrar"],
            ["Hacé", "en", "GitHub", "una", "búsqueda", "de", "cómo", "borrar"], 0, 8, roots,
        )
        assert hit == (5, "en GitHub")
        assert searchgrammar.keeps_search_conjunction(
            pack, ["busca", "como", "revisar", "y", "editar"], 0, 3, 1, roots)
        assert not searchgrammar.keeps_search_conjunction(
            pack, ["busca", "hoteles", "y", "abri", "github"], 0, 2, 1, roots)
