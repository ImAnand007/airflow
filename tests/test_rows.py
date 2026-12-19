from runtime.actions import Action
from runtime.axtree import Element, Snapshot
from runtime.progress.goals import Goal, Outcome, parse_goal
from runtime.progress.tracker import Progress
from runtime.rows import ListTraversal, RowChange, is_forward_scroll, list_rows, row_key
from runtime.session import Report


def row(index: int, label: str, **extra: object) -> Element:
    return Element(index, "AXRow", "row", label, **extra)


def screen(*rows: Element) -> Snapshot:
    return Snapshot(app={"bundle_id": "test", "pid": 1}, elements=list(rows))


def scroll_down() -> Action:
    return Action("scroll", text="down", raw="scroll down")


def test_list_rows_reads_only_rows_and_cells_on_screen() -> None:
    snapshot = Snapshot(app={"bundle_id": "test"}, elements=[
        row(1, "uno"),
        Element(2, "AXButton", "button", "Add"),
        Element(3, "AXCell", "cell", "dos"),
        row(4, "tres", offscreen=True),
        row(5, "cuatro", secure=True),
    ])

    assert list_rows(snapshot) == ["uno", "dos"]


def test_a_duplicate_row_is_not_counted_twice() -> None:
    traversal = ListTraversal()

    change = traversal.observe(["uno", "uno", "dos"])

    assert change == RowChange.NEW
    assert traversal.count == 2


def test_a_list_that_shows_a_new_row_keeps_going() -> None:
    traversal = ListTraversal()

    assert traversal.observe(["uno"]) == RowChange.NEW
    assert traversal.observe(["uno", "dos"]) == RowChange.NEW
    assert traversal.count == 2 and traversal.unchanged == 0


def test_reads_of_an_unchanged_list_without_a_scroll_never_end_it() -> None:
    traversal = ListTraversal()

    assert traversal.observe(["uno", "dos"]) == RowChange.NEW
    for _ in range(4):
        assert traversal.observe(["uno", "dos"]) == RowChange.SAME

    assert not traversal.ended and not traversal.stalled


def test_a_forward_scroll_over_settled_rows_ends_the_list() -> None:
    traversal = ListTraversal()

    assert traversal.observe(["uno"]) == RowChange.NEW
    assert traversal.observe(["uno", "dos"], forward_scroll=True) == RowChange.NEW
    assert traversal.observe(["uno", "dos"], forward_scroll=True) == RowChange.SAME
    assert traversal.observe(["uno", "dos"], forward_scroll=True) == RowChange.ENDED
    assert traversal.ended


def test_a_forward_scroll_that_never_revealed_rows_stalls_instead_of_ending() -> None:
    traversal = ListTraversal()

    assert traversal.observe(["uno", "dos"]) == RowChange.NEW
    assert traversal.observe(["uno", "dos"], forward_scroll=True) == RowChange.SAME
    assert traversal.observe(["uno", "dos"], forward_scroll=True) == RowChange.STALLED
    assert traversal.stalled and not traversal.ended


def test_only_an_explicit_forward_scroll_counts_as_end_evidence() -> None:
    assert is_forward_scroll(scroll_down())
    assert is_forward_scroll(Action("scroll", text="bottom", raw="scroll bottom"))
    assert not is_forward_scroll(Action("scroll", text="up", raw="scroll up"))
    assert not is_forward_scroll(Action("read", raw="read"))
    assert not is_forward_scroll(None)


def test_an_empty_read_never_ends_a_loading_list() -> None:
    traversal = ListTraversal()

    for _ in range(4):
        assert traversal.observe([]) == RowChange.SAME

    assert not traversal.ended and traversal.count == 0


def test_a_wait_that_shows_new_rows_counts_as_progress_again() -> None:
    traversal = ListTraversal()

    assert traversal.observe(["uno"]) == RowChange.NEW
    assert traversal.observe(["uno"]) == RowChange.SAME
    assert traversal.observe(["uno", "dos"]) == RowChange.NEW
    assert traversal.unchanged == 0


def test_a_list_end_goal_is_reached_only_after_forward_scrolls_settle() -> None:
    goal = Goal("", (), ends_at_list_end=True)
    scroll = scroll_down()
    one = screen(row(1, "uno"))
    two = screen(row(1, "uno"), row(2, "dos"))

    assert goal.inspect(one) == Outcome.PENDING
    assert goal.inspect(two, scroll) == Outcome.PENDING
    assert goal.inspect(two, scroll) == Outcome.PENDING
    assert goal.inspect(two, scroll) == Outcome.REACHED


def test_a_row_target_goal_stops_when_the_list_ends_without_the_target() -> None:
    goal = Goal("needle", (), traverses_list=True)
    scroll = scroll_down()
    one = screen(row(1, "uno"))
    two = screen(row(1, "uno"), row(2, "dos"))

    assert goal.inspect(one) == Outcome.PENDING
    assert goal.inspect(two, scroll) == Outcome.PENDING
    assert goal.inspect(two, scroll) == Outcome.PENDING
    assert goal.inspect(two, scroll) == Outcome.UNKNOWN


def test_a_row_target_goal_is_reached_when_the_target_row_appears() -> None:
    goal = Goal("needle", (), traverses_list=True)

    assert goal.inspect(screen(row(1, "uno"), row(2, "Needle"))) == Outcome.REACHED


def test_a_plain_text_goal_never_ends_on_a_static_list() -> None:
    goal = parse_goal("Look until you see Done", "en")
    snapshot = screen(row(1, "uno"), row(2, "dos"))

    assert goal is not None and goal.target == "done" and not goal.traverses_list
    assert [goal.inspect(snapshot) for _ in range(5)] == [Outcome.PENDING] * 5


def test_parse_goal_reads_a_list_end_command_in_both_languages() -> None:
    english = parse_goal("scroll down until the end of the list", "en")
    spanish = parse_goal("scrolleá hasta el final de la lista", "es")

    assert english is not None and english.ends_at_list_end
    assert spanish is not None and spanish.ends_at_list_end


def test_parse_goal_reads_a_row_target_command_in_both_languages() -> None:
    english = parse_goal("search until you find Report.pdf in the list", "en")
    spanish = parse_goal("bajá hasta encontrar Informe.pdf en la lista", "es")

    assert english is not None and english.traverses_list and english.target == "report.pdf"
    assert spanish is not None and spanish.traverses_list and spanish.target == "informe.pdf"


def test_a_list_goal_walks_its_rows_until_the_target_appears() -> None:
    goal = parse_goal("search until you find Needle in the list", "en")

    assert goal is not None and goal.traverses_list
    assert goal.inspect(screen(row(1, "uno"), row(2, "dos"))) == Outcome.PENDING
    assert goal.inspect(screen(row(1, "dos"), row(2, "Needle"))) == Outcome.REACHED


def test_a_row_label_is_matched_as_text_and_never_as_a_pattern() -> None:
    goal = Goal("a+b", ())

    assert goal.inspect(screen(row(1, "a+b"))) == Outcome.REACHED
    assert goal.inspect(screen(row(1, "aab"))) == Outcome.PENDING


def test_the_traversal_keeps_only_row_keys_and_no_text() -> None:
    traversal = ListTraversal()

    traversal.observe(["Nota privada", "otra nota"])

    assert traversal.seen == {row_key("Nota privada"), row_key("otra nota")}
    assert all(isinstance(key, int) for key in traversal.seen)


def test_scrolling_back_to_rows_already_seen_is_not_the_end() -> None:
    traversal = ListTraversal()

    assert traversal.observe(["uno", "dos"]) == RowChange.NEW
    assert traversal.observe(["tres", "cuatro"]) == RowChange.NEW
    assert traversal.observe(["uno", "dos"]) == RowChange.SAME
    assert not traversal.ended


def test_a_heading_or_read_field_with_the_target_does_not_satisfy_a_row_goal() -> None:
    goal = Goal("needle", (), traverses_list=True)
    snapshot = Snapshot(app={"bundle_id": "test"}, elements=[
        Element(1, "AXStaticText", "text", "Needle"),
        Element(2, "AXStaticText", "text", "Needle", seen=True),
        row(3, "uno"),
    ])

    assert goal.inspect(snapshot) == Outcome.PENDING


def test_a_row_goal_reads_a_voseo_target_in_spanish() -> None:
    goal = parse_goal("bajá hasta que encontrás Informe.pdf en la lista", "es")

    assert goal is not None and goal.traverses_list and goal.target == "informe.pdf"


def test_the_bottom_of_a_plain_page_is_not_a_list_goal() -> None:
    assert parse_goal("bajá hasta el fondo de la página", "es") is None
    assert parse_goal("scroll down until the bottom of the page", "en") is None


def test_repeated_reads_without_a_scroll_never_finish_a_list_goal() -> None:
    report = Report(lang="en", transcript="Scroll down until the end of the list")
    progress = Progress(report, [], Goal("", (), ends_at_list_end=True))
    snapshot = screen(row(1, "uno"), row(2, "dos"))

    for _ in range(6):
        assert progress.observe(snapshot)

    assert not report.finished and not report.error


def test_forward_scrolls_that_stop_revealing_rows_finish_a_list_goal() -> None:
    report = Report(lang="en", transcript="Scroll down until the end of the list")
    progress = Progress(report, [], Goal("", (), ends_at_list_end=True))
    scroll = scroll_down()
    first = screen(row(1, "uno"))
    last = screen(row(1, "uno"), row(2, "dos"))

    assert progress.observe(first)
    progress.applied(scroll)
    assert progress.observe(last)
    progress.applied(scroll)
    assert progress.observe(last)
    progress.applied(scroll)
    assert not progress.observe(last)

    assert report.finished and not report.error


def test_forward_scrolls_that_reveal_nothing_stop_a_list_goal_as_unknown() -> None:
    report = Report(lang="en", transcript="Scroll down until the end of the list")
    progress = Progress(report, [], Goal("", (), ends_at_list_end=True))
    scroll = scroll_down()
    snapshot = screen(row(1, "uno"), row(2, "dos"))

    assert progress.observe(snapshot)
    progress.applied(scroll)
    assert progress.observe(snapshot)
    progress.applied(scroll)
    assert not progress.observe(snapshot)

    assert not report.finished and report.error
