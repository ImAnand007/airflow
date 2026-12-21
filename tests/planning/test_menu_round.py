from tests.support.longtask_fakes import BoardSession, Planner


def test_a_menu_line_that_opened_a_menu_ends_the_round():
    planner = Planner(["menu #1\nkey escape\ncopy #1\ndone", "done"])

    session = BoardSession(planner)
    session.handle("open its menu", "en")

    assert session.ex.ran == ["menu #1"]
    assert len(planner.turns) == 2


def test_a_menu_line_the_plan_ends_on_finishes_the_request():
    planner = Planner(["menu #1\ndone", "done"])

    session = BoardSession(planner)
    session.handle("open its menu", "en")

    assert session.ex.ran == ["menu #1"]
    assert len(planner.turns) == 1
