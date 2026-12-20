from runtime import lang
from transcription.bias import HotList, HotWords, bonus_vector, pack_verbs, token_surfaces


def test_every_command_language_matches_the_unindexed_bonus_calculation() -> None:
    words = [word for code in lang.available() for word in pack_verbs(code)]
    vocabulary = {part for word in words for part in ("▁" + word[:2], word[2:4], word[-1:])}
    surfaces = token_surfaces(sorted(vocabulary))
    hot = HotWords(words)
    prepared = HotList(hot, surfaces, 2.0)
    states = [hot.advance(frozenset(), word[:2], True) for word in words[::31]]

    for state in states + [frozenset().union(*states)]:
        assert prepared.values_for(state) == bonus_vector(hot, surfaces, state, 2.0, prepared.tokens)
