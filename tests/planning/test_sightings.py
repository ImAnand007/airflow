from __future__ import annotations

from dataclasses import replace

from runtime.figures import LEAD
from runtime.placed import WINDOW_ROLE
from runtime.sightings import MOST_CHARACTERS, MOST_SIGHTINGS, Sightings
from runtime.snapshot import Element, Snapshot
from runtime.surface import SURFACE_KIND, window_label
from tests.support.longtask_fakes import board


class Clock:
    def __init__(self) -> None:
        self.now = 50.0

    def __call__(self) -> float:
        return self.now


def _shows(*texts: str, elements: list[Element] | None = None) -> Snapshot:
    return replace(board(), texts=list(texts), elements=board().elements if elements is None else elements)


def _watching(*reads: tuple[float, Snapshot]) -> str:
    clock = Clock()
    sightings = Sightings(clock)
    sightings.begin()
    for second, snapshot in reads:
        clock.now = 50.0 + second
        sightings.see("turn", snapshot)

    return sightings.note()


def test_a_text_that_came_and_went_is_told_with_its_seconds() -> None:
    note = _watching((0, _shows("Chat")), (7, _shows("Chat", "Turn left at the bridge")), (9, _shows("Chat")))

    assert note.startswith("On watch for 9 s.")
    assert note.splitlines()[1:] == ['7 s appeared: "Turn left at the bridge"', '9 s went: "Turn left at the bridge"']


def test_a_figure_that_changes_is_told_as_a_figure_and_an_hour_that_ticks_is_not() -> None:
    note = _watching((0, _shows("Bid 28.84", "9:41")), (1, _shows("Bid 28.90", "9:42")), (2, _shows("Bid 28.91", "9:43", "7")))

    assert note.splitlines() == ["On watch for 2 s. No text appeared or went on the screen since then.",
                                 LEAD, "Bid 28.84 -> Bid 28.90 -> Bid 28.91"]


def test_a_text_with_a_figure_that_some_reads_miss_does_not_push_out_what_happened() -> None:
    ages = [(second, _shows("Declined", *([f"{second} min ago", f"09:00:{second} UTC"] if second % 2 else [])))
            for second in range(11, 50)]

    note = _watching((0, _shows("Pending", "3 min ago")), *ages)

    assert '11 s appeared: "Declined"' in note
    assert '49 s appeared: "49 min ago"' in note
    assert sum(" appeared: " in line or " went: " in line for line in note.splitlines()) == MOST_SIGHTINGS


def test_a_text_that_comes_again_with_another_figure_is_told_again() -> None:
    note = _watching((0, _shows("Orders")), (10, _shows("Orders", "Order 12 is ready")), (12, _shows("Orders")),
                     (40, _shows("Orders", "Order 15 is ready")), (42, _shows("Orders")))

    assert '40 s appeared: "Order 15 is ready"' in note and '42 s went: "Order 15 is ready"' in note


def test_a_control_is_told_when_no_text_changed() -> None:
    controls = [*board().elements, Element(90, "AXButton", "button", "Accept", handle="accept")]
    secret = Element(91, "AXTextField", "textfield", "Code word", secure=True, handle="code")

    assert '3 s appeared: "Accept"' in _watching((0, _shows("Chat")), (3, _shows("Chat", elements=[*controls, secret])))
    assert "Code word" not in _watching((0, _shows("Chat")), (3, _shows("Chat", elements=[*controls, secret])))


def test_two_readers_that_list_other_texts_do_not_make_a_change_and_the_same_change_is_told_once() -> None:
    sightings = Sightings(Clock())
    for reader, snapshot in (("turn", _shows("Chat", "Footer")), ("quick", _shows("Chat")),
                             ("quick", _shows("Chat", "Hello")), ("turn", _shows("Chat", "Footer", "Hello"))):
        sightings.see(reader, snapshot)

    assert "Footer" not in sightings.note() and sightings.note().count("Hello") == 1


def test_what_an_action_of_the_task_changed_is_no_news() -> None:
    sightings = Sightings(Clock())
    sightings.see("turn", _shows("List"))
    sightings.forget_screen()
    sightings.see("turn", _shows("Details"))

    assert "Details" not in sightings.note()


def test_the_list_is_short_and_keeps_the_latest() -> None:
    many = [(index, _shows(*("word" + "x" * place for place in range(index + 1)))) for index in range(30)]
    note = _watching(*many, (40, _shows("y" * 1000)))

    lines = note.splitlines()[1:]
    assert len(lines) == MOST_SIGHTINGS
    assert all(len(line) <= MOST_CHARACTERS + 30 for line in lines)


def test_the_picture_of_the_window_is_no_news() -> None:
    pictured = Element(90, WINDOW_ROLE, SURFACE_KIND, window_label([0, 0, 1324, 868]), seen=True)
    with_picture = _shows("Chat", elements=[*board().elements, pictured])

    note = _watching((0, _shows("Chat")), (1, with_picture), (2, _shows("Chat")))

    assert note == "On watch for 2 s. No text appeared or went on the screen since then."


def test_a_text_that_a_read_missed_or_a_page_drew_again_is_no_news() -> None:
    flickers = [(second, _shows("Pending", *(["12 minutes", "00h 03m", f"09:00:{second:02d} UTC"] if second % 2 else [])))
                for second in range(5, 40)]
    note = _watching((3, _shows("Pending", "12 minutes", "00h 03m", "09:00:03 UTC")),
                     (4, _shows("Pending", "12 minutes", "00h 03m", "09:00:04 UTC", "Declined")), *flickers)

    assert note.splitlines()[1:] == ['4 s appeared: "Declined"', '5 s went: "Declined"']


def test_what_appeared_is_kept_when_many_texts_go_with_it() -> None:
    row = [f"Row {'x' * place}" for place in range(1, MOST_SIGHTINGS + 5)]

    note = _watching((0, _shows(*row)), (1, _shows(*row, "Offer")), (9, _shows("Session over")))

    assert '1 s appeared: "Offer"' in note and '9 s appeared: "Session over"' in note


def test_a_page_that_one_read_missed_whole_is_no_news() -> None:
    page = [f"Row {'x' * place}" for place in range(1, 3 * MOST_SIGHTINGS)]

    note = _watching((0, _shows(*page)), (3, _shows("Offer")), (5, _shows(*page, "Offer")))

    assert note.splitlines()[1:] == ['3 s appeared: "Offer"']


def test_a_text_that_is_back_after_a_while_is_news() -> None:
    seconds = [0.0]
    sightings = Sightings(lambda: seconds[0])
    sightings.begin()
    for second, status in ((0.0, "Online"), (5.0, "Offline"), (100.0, "Online")):
        seconds[0] = second
        sightings.see("one", _shows("Chat", status))

    assert '100 s appeared: "Online"' in sightings.note()
    assert sightings.quiet_seconds() == 0.0


def test_a_text_that_was_gone_for_a_moment_is_news_the_first_time_and_a_flicker_after_that() -> None:
    seconds = [0.0]
    sightings = Sightings(lambda: seconds[0])
    counts = []
    for second, texts in enumerate((["Taxi", "Wind"], ["Wind"], ["Taxi", "Wind"], ["Wind"], ["Taxi", "Wind"])):
        seconds[0] = float(second)
        sightings.see("one", _shows(*texts))
        counts.append((sightings.news_count, sightings.flicker_count))

    assert counts == [(0, 0), (1, 0), (1, 0), (1, 1), (1, 1)]


def test_a_text_that_flickers_does_not_count_as_new_when_it_is_back_after_a_while() -> None:
    seconds = [0.0]
    sightings = Sightings(lambda: seconds[0])
    sightings.begin()
    for second, texts in ((0.0, ["Taxi", "Wind"]), (1.0, ["Wind"]), (2.0, ["Taxi", "Wind"]), (3.0, ["Wind"]),
                          (40.0, ["Taxi", "Wind"])):
        seconds[0] = second
        sightings.see("one", _shows(*texts))

    assert (sightings.news_count, sightings.flicker_count) == (1, 2)
    assert '40 s appeared: "Taxi"' in sightings.note() and sightings.quiet_seconds() == 40.0
