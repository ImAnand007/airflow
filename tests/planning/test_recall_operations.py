import pytest

from runtime.recall import operations
from runtime.recall.enums import ScopeKind
from runtime.recall.limits import MAX_APP_CHARACTERS, MAX_FACTS, MAX_KEY_CHARACTERS, MAX_VALUE_CHARACTERS
from runtime.recall.schema import Fact, Scope, app_scope, fact_for, global_scope

GLOBAL = global_scope()
MAIL = app_scope("com.apple.mail")
SAFARI = app_scope("com.apple.safari")


def stored(facts, scope, key, value):
    return operations.remember(facts, fact_for(scope, key, value))


def test_remember_cleans_the_key_to_folded_words_and_the_value_to_one_line():
    facts = stored([], GLOBAL, "  Favorite Café!  ", "  flat\nwhite  ")

    assert facts == [Fact(GLOBAL, "favorite cafe", "flat white")]


def test_remembering_the_same_key_replaces_the_earlier_value_and_moves_it_latest():
    facts = stored([], GLOBAL, "favorite drink", "tea")
    facts = stored(facts, GLOBAL, "favorite color", "blue")
    facts = stored(facts, GLOBAL, "Favorite Drink", "coffee")

    assert [fact.key for fact in facts] == ["favorite color", "favorite drink"]
    assert operations.retrieve(facts, GLOBAL, "favorite drink") == Fact(GLOBAL, "favorite drink", "coffee")


def test_remember_does_not_change_the_given_list():
    original = stored([], GLOBAL, "favorite drink", "tea")
    snapshot = list(original)

    operations.remember(original, fact_for(GLOBAL, "favorite drink", "coffee"))

    assert original == snapshot


def test_retrieve_matches_the_explicit_key_ignoring_case_and_accents():
    facts = stored([], GLOBAL, "Café Order", "cortado")

    assert operations.retrieve(facts, GLOBAL, "cafe order") == Fact(GLOBAL, "cafe order", "cortado")


def test_retrieve_returns_none_for_a_missing_key_or_another_scope():
    facts = stored([], MAIL, "sign off", "Best, Sam")
    facts = stored(facts, GLOBAL, "favorite drink", "tea")

    assert operations.retrieve(facts, GLOBAL, "sign off") is None
    assert operations.retrieve(facts, MAIL, "favorite drink") is None
    assert operations.retrieve(facts, MAIL, "missing") is None


def test_forget_drops_only_the_key_in_the_named_scope():
    facts = stored([], GLOBAL, "sign off", "Cheers")
    facts = stored(facts, MAIL, "sign off", "Best, Sam")
    facts = stored(facts, MAIL, "theme", "dark")

    kept = operations.forget(facts, MAIL, "Sign Off")

    assert kept == [Fact(GLOBAL, "sign off", "Cheers"), Fact(MAIL, "theme", "dark")]
    assert operations.forget(kept, MAIL, "missing") == kept


def test_forget_refuses_an_empty_key():
    with pytest.raises(ValueError):
        operations.forget([], GLOBAL, "   ")


def test_clear_drops_every_fact_or_only_one_scope():
    facts = stored([], GLOBAL, "favorite drink", "tea")
    facts = stored(facts, MAIL, "sign off", "Best, Sam")

    assert operations.clear(facts, MAIL) == [Fact(GLOBAL, "favorite drink", "tea")]
    assert operations.clear(facts) == []


def test_list_facts_returns_all_or_only_the_named_scope_in_storage_order():
    facts = stored([], GLOBAL, "favorite drink", "tea")
    facts = stored(facts, MAIL, "sign off", "Best, Sam")
    facts = stored(facts, GLOBAL, "favorite color", "blue")

    assert operations.list_facts(facts) == facts
    assert operations.list_facts(facts, MAIL) == [Fact(MAIL, "sign off", "Best, Sam")]


def test_app_scopes_are_normalized_bundle_ids():
    assert app_scope("COM.Apple.Mail") == MAIL
    assert Scope(ScopeKind.GLOBAL) == GLOBAL


@pytest.mark.parametrize(
    "app",
    ["", "   ", "Mail", "../com.example.app", "com.example/app", "x" * (MAX_APP_CHARACTERS + 1)],
)
def test_an_invalid_app_scope_is_refused(app):
    with pytest.raises(ValueError):
        app_scope(app)


def test_a_scope_that_was_not_built_through_its_factory_is_refused():
    with pytest.raises(ValueError):
        Scope(ScopeKind.APP, "COM.Apple.Mail")
    with pytest.raises(ValueError):
        Scope(ScopeKind.APP, "Mail")
    with pytest.raises(ValueError):
        Scope(ScopeKind.GLOBAL, "com.apple.mail")
    with pytest.raises(ValueError):
        fact_for(None, "note", "hello")


def test_remember_refuses_a_new_key_past_the_fact_limit_but_allows_an_update():
    facts = []
    for index in range(MAX_FACTS):
        facts = stored(facts, GLOBAL, f"note {index}", f"value {index}")

    with pytest.raises(ValueError):
        stored(facts, GLOBAL, "one more", "too many")

    updated = stored(facts, GLOBAL, "note 0", "changed")
    assert len(updated) == MAX_FACTS
    assert operations.retrieve(updated, GLOBAL, "note 0").value == "changed"


@pytest.mark.parametrize(
    "key, value",
    [
        ("k" * (MAX_KEY_CHARACTERS + 1), "hello"),
        ("note", "v" * (MAX_VALUE_CHARACTERS + 1)),
        ("   ", "hello"),
        ("```", "hello"),
        ("note", " > "),
        ("note", ""),
    ],
)
def test_remember_refuses_empty_marker_only_and_overlong_fields(key, value):
    with pytest.raises(ValueError):
        fact_for(GLOBAL, key, value)


def test_non_text_fields_are_refused():
    with pytest.raises(ValueError):
        fact_for(GLOBAL, 12, "hello")


def test_cleaning_drops_prompt_markers_and_control_characters():
    fact = fact_for(GLOBAL, "System: Favorite Drink", "hello\x00world\n> quoted\n```")

    assert fact.key == "favorite drink"
    assert fact.value == "hello world quoted"


def test_render_escapes_untrusted_fields_so_they_stay_plain_data():
    fact = Fact(GLOBAL, "note", "a <b> & c\nsecond line")

    assert operations.render(fact) == "note: a &lt;b&gt; &amp; c second line"


@pytest.mark.parametrize(
    "key, value",
    [
        ("note", "my password is hunter2"),
        ("note", "the card is 4111 1111 1111 1111"),
        ("note", "mi contraseña es azul"),
        ("note", "access token abc123"),
        ("note", "{secret.1}"),
        ("{me.password}", "hello"),
        ("note", "secret recipe"),
    ],
)
def test_remember_refuses_secrets_and_credential_placeholders(key, value):
    with pytest.raises(ValueError):
        fact_for(GLOBAL, key, value)
