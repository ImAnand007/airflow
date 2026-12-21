from runtime.recall import operations
from runtime.recall.limits import MAX_FACTS, MAX_KEY_CHARACTERS, MAX_RECALL_FACTS, MAX_VALUE_CHARACTERS
from runtime.recall.relevance import planner_matches
from runtime.recall.schema import Fact, app_scope, fact_for, global_scope

GLOBAL = global_scope()
MAIL = app_scope("com.apple.mail")
SAFARI = app_scope("com.apple.safari")


def stored(facts, scope, key, value):
    return operations.remember(facts, fact_for(scope, key, value))


def test_planner_matches_the_full_key_phrase_folded_and_as_whole_words():
    facts = stored([], GLOBAL, "Café Order", "cortado")

    assert planner_matches(facts, "show my CAFE ORDER", GLOBAL) == facts


def test_planner_matches_only_whole_words_and_never_substrings():
    facts = stored([], GLOBAL, "cat name", "Michi")

    assert planner_matches(facts, "category name", GLOBAL) == []
    assert planner_matches(facts, "cats name", GLOBAL) == []
    assert planner_matches(facts, "vacation plans", GLOBAL) == []


def test_planner_requires_every_meaningful_key_word_or_the_full_phrase():
    facts = stored([], GLOBAL, "cat name", "Michi")

    assert planner_matches(facts, "where is my cat", GLOBAL) == []
    assert planner_matches(facts, "my cat name is Michi", GLOBAL) == facts


def test_planner_matches_all_key_terms_in_any_order_ignoring_function_words():
    facts = stored([], GLOBAL, "name of my cat", "Michi")

    assert planner_matches(facts, "what is my cat's name", GLOBAL) == facts


def test_planner_folds_case_and_accents_in_spanish_key_terms():
    facts = stored([], GLOBAL, "nombre de mi gato", "Michi")

    assert planner_matches(facts, "¿Cómo se llama mi gato, NOMBRE?", GLOBAL) == facts


def test_planner_never_matches_a_value_that_is_not_in_the_key():
    facts = stored([], GLOBAL, "favorite color", "project blue")

    assert planner_matches(facts, "project blue", GLOBAL) == []
    assert planner_matches(facts, "blue", GLOBAL) == []


def test_planner_ignores_a_key_made_only_of_function_words():
    facts = [Fact(GLOBAL, "the of", "value")]

    assert planner_matches(facts, "the of", GLOBAL) == []
    assert planner_matches(facts, "the", GLOBAL) == []


def test_planner_returns_nothing_for_an_empty_or_symbol_only_command():
    facts = stored([], GLOBAL, "favorite color", "blue")

    assert planner_matches(facts, "", GLOBAL) == []
    assert planner_matches(facts, "?! ...", GLOBAL) == []


def test_planner_reads_global_facts_in_global_and_in_an_app_scope():
    facts = stored([], GLOBAL, "favorite drink", "flat white")

    assert planner_matches(facts, "favorite drink", GLOBAL) == facts
    assert planner_matches(facts, "favorite drink", MAIL) == facts


def test_planner_does_not_leak_an_app_fact_to_global_or_another_app():
    facts = stored([], MAIL, "sign off", "Best, Sam")

    assert planner_matches(facts, "sign off", MAIL) == facts
    assert planner_matches(facts, "sign off", SAFARI) == []
    assert planner_matches(facts, "sign off", GLOBAL) == []


def test_planner_prefers_an_app_fact_over_a_global_fact_with_the_same_key():
    facts = stored([], MAIL, "sign off", "Best, Sam")
    facts = stored(facts, GLOBAL, "sign off", "Cheers")

    assert planner_matches(facts, "sign off", MAIL) == [facts[0]]
    assert planner_matches(facts, "sign off", GLOBAL) == [facts[1]]


def test_planner_ranks_app_facts_before_global_facts_that_also_match():
    facts = stored([], GLOBAL, "project alpha", "global notes")
    facts = stored(facts, MAIL, "project", "app notes")

    assert planner_matches(facts, "project alpha", MAIL) == [facts[1], facts[0]]


def test_planner_returns_updated_facts_and_forgets_erased_ones():
    facts = stored([], GLOBAL, "favorite drink", "tea")
    updated = stored(facts, GLOBAL, "favorite drink", "coffee")

    assert planner_matches(updated, "favorite drink", GLOBAL) == updated

    erased = operations.forget(updated, GLOBAL, "favorite drink")
    assert planner_matches(erased, "favorite drink", GLOBAL) == []


def test_planner_dedupes_duplicate_keys_to_the_newest_fact():
    facts = [
        Fact(GLOBAL, "favorite drink", "tea"),
        Fact(GLOBAL, "favorite drink", "coffee"),
    ]

    assert planner_matches(facts, "favorite drink", GLOBAL) == [facts[1]]


def test_planner_is_bounded_to_the_newest_app_then_global_matches():
    facts = []
    for index in range(MAX_RECALL_FACTS + 3):
        scope = MAIL if index % 2 else GLOBAL
        facts = stored(facts, scope, f"project alpha {index}", f"value {index}")
    command = "alpha project " + " ".join(str(index) for index in range(MAX_RECALL_FACTS + 3))

    matched = planner_matches(facts, command, MAIL)

    assert len(matched) == MAX_RECALL_FACTS
    assert [fact.key for fact in matched] == [
        "project alpha 7", "project alpha 5", "project alpha 3",
        "project alpha 1", "project alpha 6",
    ]


def test_planner_context_stays_compact_offline_for_a_full_memory():
    facts = []
    for index in range(MAX_FACTS):
        scope = MAIL if index % 2 else GLOBAL
        facts = stored(facts, scope, f"project alpha {index}", f"value {index}")
    command = "alpha project " + " ".join(str(index) for index in range(MAX_FACTS))

    assert planner_matches(facts, "weather tomorrow", MAIL) == []

    matched = planner_matches(facts, command, MAIL)
    rendered_bytes = sum(len(operations.render(fact).encode("utf-8")) for fact in matched)
    per_fact_bound = MAX_KEY_CHARACTERS + MAX_VALUE_CHARACTERS + 2

    assert len(matched) == MAX_RECALL_FACTS
    assert rendered_bytes <= MAX_RECALL_FACTS * per_fact_bound
    assert rendered_bytes < sum(len(operations.render(fact).encode("utf-8")) for fact in facts)
