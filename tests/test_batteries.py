from __future__ import annotations

import json
import os

import pytest

from benchmark import archives, batteries


def _battery_of(argv: list[str]) -> str:
    if "benchmark.run" in argv:
        return "commands"
    return os.path.basename(argv[argv.index("--file") + 1]).removesuffix("_tasks.yaml")


def _command_document(tick: int) -> dict:
    return {"meta": {"set": "day1"}, "results": [
        {"lang": code, "rows": [{"id": "shared", "ok": True, "ms_first_action": 100 + tick}]}
        for code in ("es", "en")]}


def _task_document(battery: str, code: str, tick: int) -> dict:
    return {"lang": code, "time": "2026-01-01 00:00:00",
            "tasks": [{"id": f"{battery}-one", "ok": True, "seconds": float(tick)}],
            "background": []}


def _documents(battery: str, tick: int) -> dict[str, dict]:
    if battery == "commands":
        return {f"day1-20260101-0000{tick:02d}.json": _command_document(tick)}
    prefix = "background" if battery == "background" else "tasks"
    return {f"{prefix}.{code}.json": _task_document(battery, code, tick) for code in ("es", "en")}


class FakeRunner:
    def __init__(self, out: str, failing: str = ""):
        self.out = out
        self.failing = failing
        self.calls: list[list[str]] = []
        self.tick = 0

    def __call__(self, argv) -> int:
        self.calls.append(list(argv))
        self.tick += 1
        battery = _battery_of(self.calls[-1])
        if battery == self.failing:
            return 1

        for name, document in _documents(battery, self.tick).items():
            with open(os.path.join(self.out, name), "w", encoding="utf-8") as file:
                json.dump(document, file)

        return 0


def _layout(tmp_path) -> batteries.Layout:
    out = tmp_path / "out"
    out.mkdir()
    evaluation = tmp_path / "eval"
    evaluation.mkdir()
    for name in batteries.EVAL_FILES:
        (evaluation / name).write_text("", encoding="utf-8")

    return batteries.Layout(out=str(out), evaluation=str(evaluation), archive=str(tmp_path / "batteries"))



def test_snapshot_of_a_folder_that_does_not_exist_is_empty(tmp_path):
    assert archives.snapshot(str(tmp_path / "missing")) == {}


def test_a_file_already_present_is_not_fresh(tmp_path):
    path = tmp_path / "a.json"
    path.write_text("{}", encoding="utf-8")
    before = archives.snapshot(str(tmp_path))

    assert archives.is_fresh(str(path), before) is False


def test_a_file_written_after_the_snapshot_is_fresh(tmp_path):
    before = archives.snapshot(str(tmp_path))
    path = tmp_path / "a.json"
    path.write_text("{}", encoding="utf-8")

    assert archives.is_fresh(str(path), before) is True


def test_a_file_whose_time_changed_is_fresh(tmp_path):
    path = tmp_path / "a.json"
    path.write_text("{}", encoding="utf-8")
    before = archives.snapshot(str(tmp_path))

    newer = before["a.json"] + 1000
    os.utime(path, ns=(newer, newer))

    assert archives.is_fresh(str(path), before) is True


def test_require_fresh_returns_the_named_outputs(tmp_path):
    before = archives.snapshot(str(tmp_path))
    for name in ("tasks.es.json", "tasks.en.json"):
        (tmp_path / name).write_text("{}", encoding="utf-8")

    found = archives.require_fresh_named(str(tmp_path), before, ("tasks.es.json", "tasks.en.json"))

    assert found == [str(tmp_path / "tasks.es.json"), str(tmp_path / "tasks.en.json")]


def test_require_fresh_refuses_a_missing_named_output(tmp_path):
    before = archives.snapshot(str(tmp_path))

    with pytest.raises(ValueError, match="did not write a fresh"):
        archives.require_fresh_named(str(tmp_path), before, ("tasks.es.json",))


def test_require_fresh_refuses_a_stale_named_output(tmp_path):
    (tmp_path / "tasks.es.json").write_text("{}", encoding="utf-8")
    before = archives.snapshot(str(tmp_path))

    with pytest.raises(ValueError, match="did not write a fresh"):
        archives.require_fresh_named(str(tmp_path), before, ("tasks.es.json",))


def test_require_fresh_finds_the_one_timestamped_output(tmp_path):
    (tmp_path / "day1-old.json").write_text("{}", encoding="utf-8")
    before = archives.snapshot(str(tmp_path))
    (tmp_path / "day1-new.json").write_text("{}", encoding="utf-8")

    found = archives.require_fresh_timestamped(str(tmp_path), before, "day1-")

    assert found == [str(tmp_path / "day1-new.json")]


def test_require_fresh_refuses_two_timestamped_outputs(tmp_path):
    before = archives.snapshot(str(tmp_path))
    (tmp_path / "day1-a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "day1-b.json").write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError, match="expected one"):
        archives.require_fresh_timestamped(str(tmp_path), before, "day1-")


def test_require_fresh_refuses_a_missing_timestamped_output(tmp_path):
    before = archives.snapshot(str(tmp_path))

    with pytest.raises(ValueError, match="expected one"):
        archives.require_fresh_timestamped(str(tmp_path), before, "day1-")


def test_archive_moves_an_output_and_refuses_to_overwrite_one(tmp_path):
    source = tmp_path / "tasks.es.json"
    source.write_text("{}", encoding="utf-8")
    destination = tmp_path / "run1"

    archived = archives.archive([str(source)], ["web.es.json"], str(destination))

    assert archived == [str(destination / "web.es.json")]
    assert not source.exists() and (destination / "web.es.json").exists()

    source.write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError):
        archives.archive([str(source)], ["web.es.json"], str(destination))



def test_every_battery_runs_fixed_argv_without_a_shell_or_a_risky_flag():
    for battery in batteries.battery_definitions():
        assert isinstance(battery.argv, tuple)
        assert battery.argv[0] == batteries.PYTHON and battery.argv[1] == "-m"
        assert battery.argv[2] in ("benchmark.run", "benchmark.tasks")
        assert battery.argv.count("--lang") == 2
        assert "--allow-side-effects" not in battery.argv
        assert "--brain" not in battery.argv
        assert "--dry-run" not in battery.argv
        assert not any(character in element for character in (";", "|", "&&") for element in battery.argv)


def test_the_four_batteries_cover_the_command_set_and_the_three_task_files():
    names = [battery.name for battery in batteries.battery_definitions()]

    assert names == ["commands", "web", "interface", "background"]
    joined = " ".join(element for battery in batteries.battery_definitions() for element in battery.argv)
    assert "benchmark.run" in joined and "--set day1" in joined
    for file_name in ("web_tasks.yaml", "interface_tasks.yaml", "background_tasks.yaml"):
        assert file_name in joined


def test_setup_refuses_a_missing_evaluation_file(tmp_path):
    layout = batteries.Layout(out=str(tmp_path / "out"), evaluation=str(tmp_path / "eval"),
                              archive=str(tmp_path / "batteries"))
    (tmp_path / "eval").mkdir()

    with pytest.raises(ValueError, match="evaluation files are missing"):
        batteries.require_setup(layout)


def test_execute_runs_every_battery_three_times_and_keeps_each_output_apart(tmp_path):
    layout = _layout(tmp_path)
    runner = FakeRunner(layout.out)
    folder = str(tmp_path / "batteries")

    reports = batteries.execute(runner, folder, layout)

    assert len(runner.calls) == len(batteries.battery_definitions()) * batteries.PASSES
    archived = ("commands.json", "web.es.json", "web.en.json", "interface.es.json", "interface.en.json",
                "background.es.json", "background.en.json")
    for index in range(1, batteries.PASSES + 1):
        for name in archived:
            assert os.path.isfile(os.path.join(folder, f"run{index}", name)), name
    assert [label for label, _text in reports] == ["commands", "web.es", "web.en", "interface.es",
                                                   "interface.en", "background.es", "background.en"]


def test_the_comparison_reads_the_same_task_and_language_across_the_three_runs(tmp_path):
    layout = _layout(tmp_path)
    folder = tmp_path / "batteries"
    batteries.execute(FakeRunner(layout.out), str(folder), layout)

    web = (folder / "comparison" / "web.es.md").read_text(encoding="utf-8")
    commands = (folder / "comparison" / "commands.md").read_text(encoding="utf-8")

    assert "es:web-one" in web and "## success" in web and "run 3" in web
    assert "es:shared" in commands and "en:shared" in commands


def test_a_failed_battery_stops_the_validation_before_the_later_ones(tmp_path):
    layout = _layout(tmp_path)
    runner = FakeRunner(layout.out, failing="web")

    with pytest.raises(ValueError, match="web battery failed with exit code 1"):
        batteries.execute(runner, str(tmp_path / "batteries"), layout)

    assert [_battery_of(call) for call in runner.calls] == ["commands", "web"]


def test_a_run_that_writes_nothing_is_refused(tmp_path):
    layout = _layout(tmp_path)

    def runner(argv) -> int:
        return 0

    with pytest.raises(ValueError, match="fresh"):
        batteries.execute(runner, str(tmp_path / "batteries"), layout)


def test_a_stale_output_is_refused(tmp_path):
    layout = _layout(tmp_path)
    (tmp_path / "out" / "day1-20260101-000000.json").write_text("{}", encoding="utf-8")

    def runner(argv) -> int:
        return 0

    with pytest.raises(ValueError, match="fresh"):
        batteries.execute(runner, str(tmp_path / "batteries"), layout)


def test_an_existing_validation_folder_is_never_reused(tmp_path):
    layout = _layout(tmp_path)
    folder = tmp_path / "batteries"
    folder.mkdir()

    with pytest.raises(FileExistsError):
        batteries.execute(FakeRunner(layout.out), str(folder), layout)



def test_proposed_folder_names_a_folder_but_makes_nothing(tmp_path):
    folder = batteries.proposed_folder(str(tmp_path / "batteries"))

    assert folder.startswith(str(tmp_path / "batteries"))
    assert not os.path.exists(folder)


def test_plan_text_shows_every_command_and_where_results_would_be_kept(tmp_path):
    layout = batteries.Layout(out=str(tmp_path / "out"), evaluation=str(tmp_path / "eval"),
                              archive=str(tmp_path / "batteries"))

    text = batteries.plan_text(batteries.proposed_folder(layout.archive), layout)

    assert str(tmp_path / "out") in text and str(tmp_path / "batteries") in text
    for battery in batteries.battery_definitions():
        assert f"[{battery.name}] " + " ".join(battery.argv) in text
    assert "background_tasks.yaml" in text
    assert not os.path.exists(tmp_path / "batteries")


def test_the_default_prints_the_plan_and_runs_nothing(capsys):
    code = batteries.main([])

    text = capsys.readouterr().out
    assert code == 0
    assert "--execute" in text
    assert "benchmark.run" in text and "benchmark.tasks" in text
    assert "Accessibility" in text
