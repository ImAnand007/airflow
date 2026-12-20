from runtime import longtask
from runtime.intelligence.catalog import FAST, THINKING
from tests.planning.test_longtask import BoardSession, Planner


class TieredPlanner(Planner):
    tier = None

    def plan(self, lang, transcript, snap, history, notes=None, picture=None, system=None):
        self.tiers = [*getattr(self, "tiers", []), self.tier]
        yield from super().plan(lang, transcript, snap, history, notes, picture, system)


def test_a_task_with_automatic_turns_plans_on_the_thinking_tier() -> None:
    planner = TieredPlanner(["press #1", "done"])

    BoardSession(planner).handle("play a game", "en", max_rounds=longtask.AutomaticTurns(4))

    assert planner.tiers and set(planner.tiers) == {THINKING}


def test_a_command_after_a_task_goes_back_to_the_fast_tier() -> None:
    planner = TieredPlanner(["press #1", "done", "press #2"])
    session = BoardSession(planner)
    session.handle("play a game", "en", max_rounds=longtask.AutomaticTurns(4))
    planner.tiers = []

    session.handle("press two", "en", max_rounds=1)

    assert planner.tiers and set(planner.tiers) == {FAST}


def test_a_planner_without_tiers_is_left_alone() -> None:
    planner = Planner(["press #1"])

    BoardSession(planner).handle("press one", "en", max_rounds=1)

    assert not hasattr(planner, "tier")
