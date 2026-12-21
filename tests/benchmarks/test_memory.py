from pathlib import Path

import pytest

from runtime.recall import operations, store
from runtime.recall.schema import Fact, Scope, app_scope, fact_for, global_scope

GLOBAL = global_scope()
MAIL = app_scope("com.example.mail")
MAPS = app_scope("com.example.maps")
NOTES = app_scope("com.example.notes")


def _remember(facts: list[Fact], scope: Scope, key: str, value: str) -> list[Fact]:
    """Store one explicitly user-directed fact in the given scope."""
    return operations.remember(facts, fact_for(scope, key, value))


def _load_day(path: Path) -> list[Fact]:
    """Read the facts available at the start of a new session."""
    return store.load(str(path))


def _save_day(path: Path, facts: list[Fact]) -> None:
    """Persist one session's facts for the next day."""
    store.save(facts, str(path))


def test_a_second_session_recalls_global_and_app_scoped_facts_for_the_same_user(tmp_path: Path) -> None:
    """Facts saved one day are recalled in their own scope after a fresh store load."""
    path = tmp_path / "recall.json"
    first_day = _load_day(path)
    first_day = _remember(first_day, GLOBAL, "favorite drink", "flat white")
    first_day = _remember(first_day, MAIL, "sign off", "Best, Alex")
    first_day = _remember(first_day, MAPS, "usual route", "home to studio")
    _save_day(path, first_day)

    second_day = _load_day(path)

    assert operations.recall(second_day, "favorite drink", GLOBAL) == [first_day[0]]
    assert operations.recall(second_day, "sign off", MAIL) == [first_day[1]]
    assert operations.recall(second_day, "usual route", MAPS) == [first_day[2]]
    assert operations.recall(second_day, "favorite drink", MAIL) == []
    assert operations.recall(second_day, "sign off", GLOBAL) == []
    assert operations.recall(second_day, "usual route", NOTES) == []


def test_a_changed_fact_replaces_old_information_and_survives_the_next_day(tmp_path: Path) -> None:
    """Updating one key with new information leaves only the latest value in the store."""
    path = tmp_path / "recall.json"
    first_day = _load_day(path)
    first_day = _remember(first_day, GLOBAL, "favorite drink", "oolong")
    first_day = _remember(first_day, GLOBAL, "favorite snack", "almonds")
    _save_day(path, first_day)

    second_day = _load_day(path)
    second_day = _remember(second_day, GLOBAL, "Favorite Drink", "cortado")
    _save_day(path, second_day)

    third_day = _load_day(path)
    assert operations.retrieve(third_day, GLOBAL, "favorite drink") == fact_for(
        GLOBAL, "favorite drink", "cortado"
    )
    assert operations.recall(third_day, "drink", GLOBAL) == [
        fact_for(GLOBAL, "favorite drink", "cortado")
    ]
    assert operations.retrieve(third_day, GLOBAL, "favorite snack") == fact_for(
        GLOBAL, "favorite snack", "almonds"
    )
    assert "oolong" not in path.read_text(encoding="utf-8")


def test_erasing_one_fact_and_then_everything_survives_fresh_loads(tmp_path: Path) -> None:
    """Forget and clear changes persist for later sessions without touching unrelated facts."""
    path = tmp_path / "recall.json"
    first_day = _load_day(path)
    first_day = _remember(first_day, GLOBAL, "favorite drink", "flat white")
    first_day = _remember(first_day, MAIL, "sign off", "Best, Alex")
    _save_day(path, first_day)

    second_day = _load_day(path)
    second_day = operations.forget(second_day, MAIL, "Sign Off")
    _save_day(path, second_day)

    third_day = _load_day(path)
    assert operations.retrieve(third_day, MAIL, "sign off") is None
    assert operations.recall(third_day, "favorite drink", GLOBAL) == [
        fact_for(GLOBAL, "favorite drink", "flat white")
    ]
    assert operations.forget(third_day, MAIL, "sign off") == third_day

    fourth_day = _load_day(path)
    _save_day(path, operations.clear(fourth_day))

    fifth_day = _load_day(path)
    assert fifth_day == []


def test_recall_of_unrelated_page_text_stores_nothing_new(tmp_path: Path) -> None:
    """Unrelated commands and page text are read only and never become persisted facts."""
    path = tmp_path / "recall.json"
    first_day = _remember(_load_day(path), GLOBAL, "favorite drink", "flat white")
    _save_day(path, first_day)

    page_text = "Quarterly invoice INV-2048 totals 915 euros and is due Friday"
    second_day = _load_day(path)

    assert operations.recall(second_day, "weather tomorrow", GLOBAL) == []
    assert operations.recall(second_day, page_text, GLOBAL) == []
    assert second_day == first_day

    _save_day(path, second_day)
    third_day = _load_day(path)
    stored_text = path.read_text(encoding="utf-8")
    assert third_day == first_day
    assert "INV-2048" not in stored_text
    assert "915 euros" not in stored_text


def test_placeholder_attempts_do_not_leak_into_the_persisted_store(tmp_path: Path) -> None:
    """Rejected placeholder facts leave stored facts intact across later sessions."""
    path = tmp_path / "recall.json"
    first_day = _remember(_load_day(path), GLOBAL, "favorite drink", "flat white")
    _save_day(path, first_day)

    second_day = _load_day(path)
    with pytest.raises(ValueError):
        operations.remember(second_day, Fact(GLOBAL, "profile", "{me.password}"))
    with pytest.raises(ValueError):
        operations.remember(second_day, Fact(GLOBAL, "{secret.7}", "hello"))

    assert second_day == first_day
    _save_day(path, second_day)
    third_day = _load_day(path)
    stored_text = path.read_text(encoding="utf-8")
    assert third_day == first_day
    assert "{me.password}" not in stored_text
    assert "{secret.7}" not in stored_text
    recalled = operations.recall(third_day, "favorite drink", GLOBAL)
    assert [operations.render(fact) for fact in recalled] == ["favorite drink: flat white"]
