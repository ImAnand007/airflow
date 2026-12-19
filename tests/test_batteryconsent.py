from argparse import Namespace
from dataclasses import replace

from benchmark import tasks


def test_unattended_batteries_exclude_preapproved_tasks() -> None:
    task = tasks.load()[0]
    ordinary = replace(task, says_yes=())
    preapproved = replace(task, says_yes=("send", "credentials"))
    options = Namespace(only=[], tags=[], limit=None, skip_preapproved=True)

    assert tasks._select([ordinary, preapproved], options) == [ordinary]


def test_every_automated_task_run_disables_simulated_consent() -> None:
    from benchmark.batteries import battery_definitions

    for battery in battery_definitions():
        if "benchmark.tasks" in battery.argv:
            assert "--skip-preapproved" in battery.argv
