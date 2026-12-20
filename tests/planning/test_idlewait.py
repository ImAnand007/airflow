from tests.planning.test_longtask import BoardSession, Planner


def test_an_explicit_wait_does_not_pay_a_second_settle() -> None:
    session = BoardSession(Planner(["wait", "done"]))
    session.settle_s = 0.35

    session.handle("Wait", "en")

    assert session.reader.pumped == [0.25]
