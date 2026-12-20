from runtime.answerevidence import check_answer
from runtime.snapshot import Snapshot


def test_a_claim_cannot_join_a_person_with_an_unrelated_role() -> None:
    snapshot = Snapshot(app={}, texts=["Alice editor", "Bob admin"])

    assert not check_answer("Alice is admin.", snapshot, [], False, "en").all_facts_backed
    assert check_answer("Alice is editor.", snapshot, [], False, "en").all_facts_backed


def test_a_claim_cannot_join_different_lines_of_a_page() -> None:
    rows = ["Alice editor\nBob admin"]

    assert not check_answer("Bob is editor.", None, rows, False, "en").all_facts_backed
    assert check_answer("Bob is admin.", None, rows, False, "en").all_facts_backed


def test_repeated_field_labels_start_a_new_record() -> None:
    snapshot = Snapshot(app={}, texts=["Name: Alice", "Role: Editor", "Name: Bob", "Role: Admin"])
    assert check_answer("Alice is editor.", snapshot, [], False, "en").all_facts_backed
    assert not check_answer("Alice is admin.", snapshot, [], False, "en").all_facts_backed
