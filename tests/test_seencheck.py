from runtime import pointwords, seencheck
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot


def seen(i=1, label="Save", frame=(100.0, 100.0, 40.0, 20.0)):
    return Element(i, "AXStaticText", "link", label, frame=list(frame) if frame else frame, seen=True)


def element(i=2, label="Carpeta", frame=(300.0, 100.0, 40.0, 20.0)):
    return Element(i, "AXButton", "button", label, frame=list(frame), handle=f"h{i}")


def reading(under):
    return lambda *_args: under


def snapshot(*elements):
    return Snapshot(app={"pid": 7}, elements=list(elements))


def test_a_fresh_reading_with_the_same_label_is_accepted():
    assert seencheck.verify_target(object(), 7, seen(), reading(pointwords.Under(words="Save"))) is None


def test_whitespace_does_not_make_the_same_label_a_mismatch():
    assert seencheck.matches_label("Save changes", " Save   changes ")


def test_matching_only_normalizes_whitespace_and_not_letter_case():
    assert not seencheck.matches_label("Save", "save")


def test_a_label_longer_than_eighty_characters_matches_when_it_is_identical():
    label = "a" * 80 + " Save changes"

    assert seencheck.matches_label(label, label)


def test_labels_that_share_the_first_eighty_characters_are_not_accepted():
    prefix = "a" * 80

    assert not seencheck.matches_label(prefix + "Save", prefix + "Delete")
    assert not seencheck.matches_label(prefix + "Save", prefix + "Save | " + prefix + "Delete")


def test_repeated_identical_labels_at_the_point_are_accepted():
    assert seencheck.matches_label("Save changes", "Save changes | Save changes")


def test_repeated_labels_with_extra_whitespace_are_accepted():
    assert seencheck.matches_label("Save changes", " Save   changes | Save changes ")


def test_a_different_label_is_not_accepted():
    assert not seencheck.matches_label("Save", "Delete")


def test_words_with_both_the_expected_and_a_conflicting_label_are_not_accepted():
    assert not seencheck.matches_label("Save", "Save | Delete")
    assert not seencheck.matches_label("Delete", "Delete | Save")


def test_a_label_that_contains_the_expected_text_is_not_an_exact_match():
    assert not seencheck.matches_label("Save", "Save changes")


def test_an_empty_expected_label_never_matches():
    assert not seencheck.matches_label("", "Save") and not seencheck.matches_label("Save", "")


def test_an_unreadable_point_is_stale():
    under = pointwords.Under(readable=False)

    assert seencheck.verify_target(object(), 7, seen(), reading(under)) == seencheck.STALE_SEEN


def test_a_point_outside_the_window_is_stale():
    assert seencheck.verify_target(object(), 7, seen(), reading(pointwords.Under(inside=False))) == seencheck.STALE_SEEN


def test_a_missing_read_is_stale():
    assert seencheck.verify_target(object(), 7, seen(), reading(pointwords.Under(words=""))) == seencheck.STALE_SEEN


def test_a_mismatched_label_is_stale():
    under = pointwords.Under(words="Delete")

    assert seencheck.verify_target(object(), 7, seen(), reading(under)) == seencheck.STALE_SEEN


def test_a_mixed_label_is_stale():
    under = pointwords.Under(words="Save | Delete")

    assert seencheck.verify_target(object(), 7, seen(), reading(under)) == seencheck.STALE_SEEN


def test_a_conflicting_ax_name_is_stale_even_when_the_words_match():
    under = pointwords.Under(words="Save", name="Delete")

    assert seencheck.verify_target(object(), 7, seen(), reading(under)) == seencheck.STALE_SEEN


def test_a_conflicting_ax_name_after_eighty_matching_characters_is_stale():
    prefix = "a" * 80
    label = prefix + "Save"
    under = pointwords.Under(words=label, name=prefix + "Delete")

    assert seencheck.verify_target(object(), 7, seen(label=label), reading(under)) == seencheck.STALE_SEEN


def test_a_matching_ax_name_is_accepted_with_the_matching_words():
    under = pointwords.Under(words="Save", name="Save")

    assert seencheck.verify_target(object(), 7, seen(), reading(under)) is None


def test_an_invalid_pid_is_rejected_before_the_injected_read():
    calls = []

    def read(*_args):
        calls.append(1)
        return pointwords.Under(words="Save")

    for pid in (None, 0, -3, True, False, "7", 7.5):
        assert seencheck.read_under(object(), pid, seen(), read) is None
    assert calls == []


def test_an_invalid_pid_makes_a_seen_target_stale_before_the_injected_read():
    calls = []

    def read(*_args):
        calls.append(1)
        return pointwords.Under(words="Save")

    for pid in (None, 0, -3, True, False, "7", 7.5):
        assert seencheck.verify_target(object(), pid, seen(), read) == seencheck.STALE_SEEN
    assert calls == []


def test_a_missing_pid_is_rejected_without_a_fallback_read():
    assert seencheck.read_under(object(), None, seen(), None) is None
    assert seencheck.read_under(object(), 0, seen(), None) is None


def test_a_foreign_pid_is_rejected_without_a_fallback_read():
    for pid in (-3, True, False, "7", 7.5):
        assert seencheck.read_under(object(), pid, seen(), None) is None


def test_a_bad_frame_is_stale_without_a_read():
    calls = []

    def read(*_args):
        calls.append(1)
        return pointwords.Under(words="Save")

    for frame in (None, (0.0, 0.0, 0.0, 20.0), (0.0, 0.0, float("nan"), 20.0)):
        assert seencheck.verify_target(object(), 7, seen(frame=frame), read) == seencheck.STALE_SEEN
    assert calls == []


def test_a_seen_target_without_a_label_is_stale():
    under = pointwords.Under(words="Save")

    assert seencheck.verify_target(object(), 7, seen(label=""), reading(under)) == seencheck.STALE_SEEN


def test_a_reader_that_fails_or_returns_another_type_is_stale():
    def failing(*_args):
        raise OSError("capture failed")

    assert seencheck.verify_target(object(), 7, seen(), failing) == seencheck.STALE_SEEN
    assert seencheck.verify_target(object(), 7, seen(), lambda *_: object()) == seencheck.STALE_SEEN


def test_fresh_words_are_empty_when_the_point_cannot_be_read():
    assert seencheck.fresh_words(object(), 7, seen(), reading(pointwords.Under(readable=False))) == ""


def test_fresh_words_are_the_label_when_the_point_is_readable():
    assert seencheck.fresh_words(object(), 7, seen(), reading(pointwords.Under(words="Save"))) == "Save"


def test_a_press_on_a_seen_target_checks_that_target():
    target = seen()

    assert seencheck.seen_targets(parse_line("press #1"), snapshot(target)) == (target,)


def test_an_explicitly_pointed_action_leaves_seen_checks_to_pointrules():
    target = seen()
    screen = snapshot(target)

    assert seencheck.seen_targets(parse_line("press #1 10 10"), screen) == ()
    assert seencheck.seen_targets(parse_line("drag #1 1 1 5 5"), screen) == ()


def test_a_drag_between_elements_checks_every_seen_endpoint():
    source = seen()
    destination = seen(2, "Carpeta", (300.0, 100.0, 40.0, 20.0))

    assert seencheck.seen_targets(parse_line("drag #1 #2"), snapshot(source, destination)) == (source, destination)


def test_a_drag_to_an_offset_checks_seen_targets_at_its_destination():
    source = seen(1, "archivo.txt", (100.0, 100.0, 20.0, 20.0))
    destination = seen(2, "Save", (300.0, 100.0, 40.0, 20.0))
    elsewhere = seen(3, "Other", (500.0, 300.0, 40.0, 20.0))

    found = seencheck.seen_targets(parse_line("drag #1 190 0"), snapshot(source, destination, elsewhere))

    assert found == (source, destination)


def test_no_snapshot_means_nothing_to_check():
    assert seencheck.seen_targets(parse_line("press #1"), None) == ()
