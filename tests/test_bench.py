"""The benchmark's scoring and its URL check, with no Mac, no models and no audio.

The benchmark itself is never run here (AGENTS.md rule 1): the benchmark scores a command and
merges the utterances of one command through pure functions, and `check` is driven with a fake
reader whose accessibility layer refuses to be read, which is how a URL check that peeked at a
text field would be caught.
"""
from __future__ import annotations

import pytest

from benchmark import run as bench_run
from runtime import context
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE
from runtime.live import LiveReport


class _Refuse:
    """A fake AX layer that fails loudly if anything reads a value from the screen."""

    def attr(self, handle, name):
        raise AssertionError(f"read {name} from the screen")

    def attr_raw(self, handle, name):
        raise AssertionError(f"read {name} from the screen")


class _Reader:
    def __init__(self):
        self.ax = _Refuse()


def _snap(kinds=("textfield",)) -> Snapshot:
    return Snapshot(app={"bundle_id": "com.apple.Safari", "pid": 1},
                    elements=[Element(id=i + 1, role="AXTextField", kind=k, label="") for i, k in enumerate(kinds)])


def _action(line: str, status: str = DONE, source: str = "fast", t: float = 0.0, t_done: float = 0.0) -> dict:
    return {"line": line, "status": status, "detail": "", "source": source, "t": t, "t_done": t_done}


def _patch_check(monkeypatch, page: str) -> None:
    monkeypatch.setattr(bench_run.axtree, "capture", lambda reader, menus=False: _snap())
    monkeypatch.setattr(context, "front_url", lambda reader: page)


def test_a_command_the_speech_model_heard_nothing_for_is_a_failure():
    assert bench_run.grade(dry_run=False, has_report=False, checked=None) == (False, "no transcript")


def test_a_dry_run_is_never_scored():
    assert bench_run.grade(dry_run=True, has_report=False, checked=None)[0] is None
    assert bench_run.grade(dry_run=True, has_report=True, checked=(False, "x"))[0] is None


def test_a_scored_command_reports_the_final_state_check():
    assert bench_run.grade(dry_run=False, has_report=True, checked=(True, "")) == (True, "")
    assert bench_run.grade(dry_run=False, has_report=True, checked=(False, "front app is x")) == (False, "front app is x")


def test_the_url_check_reads_only_the_page_in_front(monkeypatch):
    """A URL sitting in a text field must not make a page that is not there pass."""
    _patch_check(monkeypatch, "https://example.com/none")
    ok, why = bench_run.check(_Reader(), {"url_any": ["youtube"]})
    assert ok is False
    assert "page" in why


def test_the_url_check_passes_when_the_page_is_the_expected_one(monkeypatch):
    _patch_check(monkeypatch, "https://www.youtube.com/watch?v=1")
    assert bench_run.check(_Reader(), {"url_any": ["youtube"]}) == (True, "")


def test_url_none_fails_on_the_page_that_is_still_open(monkeypatch):
    _patch_check(monkeypatch, "https://example.com/whatever")
    ok, why = bench_run.check(_Reader(), {"url_none": ["example.com"]})
    assert ok is False
    assert "still" in why


def test_url_verdict_decodes_and_folds():
    assert bench_run.url_verdict("https://es.wikipedia.org/wiki/S%C3%AD", {"url_any": ["wikipedia"]}) == (True, "")
    assert bench_run.url_verdict("", {"url_any": ["wikipedia"]})[0] is False
    assert bench_run.url_verdict("", {"url_none": ["wikipedia"]}) == (True, "")


def test_merging_utterances_sums_calls_and_cost_and_keeps_every_error():
    first = LiveReport(lang="es", transcript="abrí notas")
    first.actions = [_action('open_app "Notes"')]
    first.used_brain, first.cost_usd, first.cloud_calls, first.error = False, 0.02, 1, "first"
    second = LiveReport(lang="es", transcript="y escribí hola")
    second.actions = [_action('type #4 "hola"', source="brain")]
    second.used_brain, second.cost_usd, second.cloud_calls, second.error = True, 0.03, 1, "second"
    second.brain_calls = [{"ms_first_line": 40}]

    merged = bench_run.merge_utterances([first, second], [100.0, 104.0])

    assert merged.cloud_calls == 2
    assert merged.cost_usd == pytest.approx(0.05)
    assert merged.error == "first | second"
    assert merged.used_brain is True
    assert len(merged.actions) == 2
    assert merged.brain_calls == second.brain_calls


def test_merging_times_the_first_action_from_the_utterance_that_produced_it():
    first = LiveReport(lang="es", transcript="abrí notas")
    first.actions = [_action("press #1", t=50.0, t_done=500.0)]
    second = LiveReport(lang="es", transcript="y nada más")     # nothing ran in the second utterance
    second.actions = []

    merged = bench_run.merge_utterances([first, second], [100.0, 104.0])

    assert merged.ms_first_action == 50.0                      # from the end of the first utterance
    assert merged.ms_done == pytest.approx(-3500.0)            # finished before the last speech ended
    assert merged.actions[0]["t"] == pytest.approx(-3950.0)    # pooled into the last utterance's frame
    assert merged.actions[0]["t_done"] == pytest.approx(-3500.0)


def test_merging_times_the_last_action_from_the_last_utterance():
    first = LiveReport(lang="es", transcript="uno")
    first.actions = [_action("press #1", t=50.0, t_done=500.0)]
    second = LiveReport(lang="es", transcript="dos")
    second.actions = [_action("press #2", t=30.0, t_done=900.0)]

    merged = bench_run.merge_utterances([first, second], [100.0, 104.0])

    assert merged.ms_first_action == 50.0
    assert merged.ms_done == pytest.approx(900.0)


def test_stages_say_who_started_the_first_action_and_how_long_each_kind_of_action_takes():
    from benchmark.run import stages
    rows = [
        {"actions": [{"line": 'open_app "Notes"', "status": "done", "source": "fast", "t": -120.0, "t_done": -40.0}], "brain_ms": []},
        {"actions": [{"line": "press #4", "status": "done", "source": "brain", "t": 380.0, "t_done": 600.0},
                     {"line": "press #9", "status": "failed", "source": "brain", "t": 700.0, "t_done": 710.0}], "brain_ms": [150.0]},
        {"actions": [], "brain_ms": []},                                   # silence: nothing to time, still a row
    ]
    s = stages(rows)
    assert s["first_action_start"]["rules"] == {"median": -120.0, "p95": -120.0, "n": 1}       # begun while the user spoke
    assert s["first_action_start"]["model"]["median"] == 380.0
    assert s["action_duration"]["open_app"]["median"] == 80.0
    assert s["action_duration"]["press"] == {"median": 220.0, "p95": 220.0, "n": 1}            # a failed action is not timed
    assert s["model_first_line"] == {"median": 150.0, "p95": 150.0, "n": 1}
