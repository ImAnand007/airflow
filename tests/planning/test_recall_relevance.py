from runtime.recall import operations
from runtime.recall.limits import MAX_RECALL_FACTS
from runtime.recall.relevance import planner_matches
from runtime.recall.schema import Fact, Scope, app_scope, fact_for, global_scope

GLOBAL = global_scope()
MAIL = app_scope("com.apple.mail")
SAFARI = app_scope("com.apple.safari")


def stored(facts: list[Fact], scope: Scope, key: str, value: str) -> list[Fact]:
    return operations.remember(facts, fact_for(scope, key, value))


def test_recall_matches_whole_words_after_folding_case_and_accents():
    facts = stored([], GLOBAL, "Café Order", "cortado")
    facts = stored(facts, GLOBAL, "cat name", "Michi")

    assert operations.recall(facts, "my CAFE order", GLOBAL) == [facts[0]]
    assert operations.recall(facts, "where is my cat", GLOBAL) == [facts[1]]


def test_recall_does_not_match_substrings_of_a_key_or_value():
    facts = stored([], GLOBAL, "cat name", "Michi")

    assert operations.recall(facts, "vacation plans", GLOBAL) == []
    assert operations.recall(facts, "category", GLOBAL) == []
    assert operations.recall(facts, "cats", GLOBAL) == []


def test_recall_ignores_common_function_words_from_the_language_packs():
    facts = stored([], GLOBAL, "favorite color", "the sky is blue")

    assert operations.recall(facts, "what is my name", GLOBAL) == []


def test_recall_returns_nothing_without_a_shared_keyword():
    facts = stored([], GLOBAL, "favorite color", "blue")

    assert operations.recall(facts, "weather tomorrow", GLOBAL) == []


def test_recall_returns_nothing_for_an_empty_or_symbol_only_command():
    facts = stored([], GLOBAL, "favorite color", "blue")

    assert operations.recall(facts, "", GLOBAL) == []
    assert operations.recall(facts, "?! ...", GLOBAL) == []


def test_recall_ranks_key_matches_before_value_matches_and_newer_first():
    facts = stored([], GLOBAL, "status", "project alpha is going well")
    facts = stored(facts, GLOBAL, "project alpha", "notes")
    facts = stored(facts, GLOBAL, "meeting", "project alpha review")
    facts = stored(facts, GLOBAL, "other", "nothing relevant")

    recalled = operations.recall(facts, "project alpha", GLOBAL)

    assert [fact.key for fact in recalled] == ["project alpha", "meeting", "status"]


def test_recall_ranks_a_key_match_above_many_value_matches():
    facts = stored([], GLOBAL, "project alpha", "notes")
    facts = stored(facts, GLOBAL, "other", "project alpha status review")

    recalled = operations.recall(facts, "project alpha status review", GLOBAL)

    assert [fact.key for fact in recalled] == ["project alpha", "other"]


def test_recall_does_not_leak_an_app_fact_to_another_app_or_to_global():
    facts = stored([], MAIL, "sign off", "Best, Sam")

    assert operations.recall(facts, "sign off", SAFARI) == []
    assert operations.recall(facts, "sign off", GLOBAL) == []
    assert operations.recall(facts, "sign off", MAIL) == [facts[0]]


def test_recall_does_not_leak_a_global_fact_into_an_app_scope():
    facts = stored([], GLOBAL, "favorite drink", "flat white")

    assert operations.recall(facts, "favorite drink", MAIL) == []
    assert operations.recall(facts, "favorite drink", GLOBAL) == [facts[0]]


def test_recall_is_bounded_to_the_newest_matching_facts():
    facts: list[Fact] = []
    for index in range(MAX_RECALL_FACTS + 3):
        facts = stored(facts, GLOBAL, f"project {index}", f"value {index}")

    recalled = operations.recall(facts, "project", GLOBAL)

    assert len(recalled) == MAX_RECALL_FACTS
    assert [fact.key for fact in recalled] == [f"project {index}" for index in range(MAX_RECALL_FACTS + 2, 2, -1)]


def test_planner_matches_ignore_values():
    facts = stored([], GLOBAL, "favorite color", "project blue")

    assert planner_matches(facts, "project blue", GLOBAL) == []
    assert planner_matches(facts, "blue", GLOBAL) == []


def test_planner_matches_ignore_short_or_numeric_keys():
    facts = [Fact(GLOBAL, "id", "seven"), Fact(GLOBAL, "42", "answer"), Fact(GLOBAL, "go", "now")]

    assert planner_matches(facts, "id 42 go", GLOBAL) == []


def test_planner_matches_ignore_keys_made_only_of_function_words():
    facts = [Fact(GLOBAL, "the of", "value")]

    assert planner_matches(facts, "the of", GLOBAL) == []
