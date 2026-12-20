"""The judge, look-strict, idle-release and metrics settings over the wire and in the file."""
from __future__ import annotations

import json

import pytest

from runtime import preferences, server, wire


@pytest.fixture(autouse=True)
def clean_preferences():
    preferences.reset()
    yield
    preferences.reset()


@pytest.fixture
def settings_path(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("FREEFALL_SETTINGS", str(path))
    monkeypatch.setenv("FREEFALL_CLOUD", "off")
    return path


def test_the_judge_and_recording_settings_round_trip_through_a_settings_record():
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto","judge":false,'
                         '"judge_model":"groq:fast-judge","look_strict":true,"idle_release":false,'
                         '"metrics":false}}')
    settings = record.settings

    assert (settings.judge, settings.judge_model) == (False, "groq:fast-judge")
    assert (settings.look_strict, settings.idle_release, settings.metrics) == (True, False, False)
    assert wire.decode(wire.encode(record)) == record


def test_the_judge_and_recording_settings_round_trip_through_a_change():
    record = wire.decode('{"v":1,"type":"settings_set","changes":{"judge":false,'
                         '"judge_model":"groq:fast-judge","look_strict":true,"idle_release":false,'
                         '"metrics":false}}')

    assert record == wire.SettingsSet(wire.Changes(judge=False, judge_model="groq:fast-judge",
                                                   look_strict=True, idle_release=False, metrics=False))
    assert wire.decode(wire.encode(record)) == record


def test_a_settings_record_without_the_judge_and_recording_fields_reads_the_defaults():
    record = wire.decode('{"v":1,"type":"settings","settings":{"language":"auto","activation":"hold",'
                         '"hold_key":"right_option","cloud":"auto","account":"auto"}}')
    settings = record.settings

    assert (settings.judge, settings.judge_model) == (True, "")
    assert (settings.look_strict, settings.idle_release, settings.metrics) == (False, True, True)


@pytest.mark.parametrize("value", ["line one\nline two", "line\ttab", "x" * 201, 5])
def test_a_judge_model_that_is_not_one_bounded_line_is_rejected(value):
    with pytest.raises(wire.WireError):
        wire.decode(json.dumps({"v": 1, "type": "settings_set", "changes": {"judge_model": value}}))


def test_the_judge_and_recording_preferences_survive_a_save_and_a_reload(tmp_path):
    path = tmp_path / "settings.json"

    preferences.save(preferences.Preferences(judge=False, judge_model="groq:fast-judge", look_strict=True,
                                             idle_release=False, metrics=False), str(path))
    reloaded = preferences.load(str(path))

    assert (reloaded.judge, reloaded.judge_model) == (False, "groq:fast-judge")
    assert (reloaded.look_strict, reloaded.idle_release, reloaded.metrics) == (True, False, False)


def test_an_old_settings_file_reads_the_judge_and_recording_defaults(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"mode": "wake"}), encoding="utf-8")

    preferences.load(str(path))

    assert preferences.judge(True) is True and preferences.judge_model("") == ""
    assert preferences.look_strict(False) is False and preferences.look_strict(True) is True
    assert preferences.idle_release() is True and preferences.metrics() is True


def test_a_judge_model_that_is_not_one_line_is_dropped_from_the_file(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"judge_model": "one\ntwo"}), encoding="utf-8")

    reloaded = preferences.load(str(path))

    assert reloaded.judge_model is None
    assert preferences.judge_model("planner/model") == "planner/model"


def test_the_store_reports_the_judge_and_recording_settings(settings_path):
    store = server.SettingsStore()

    answer = store.apply(wire.Changes(judge=False, judge_model="groq:fast-judge", look_strict=True,
                                      idle_release=False, metrics=False))

    assert (answer.judge, answer.judge_model) == (False, "groq:fast-judge")
    assert (answer.look_strict, answer.idle_release, answer.metrics) == (True, False, False)
    assert server.SettingsStore().read().judge is False


def test_the_store_reads_the_shipped_judge_and_recording_settings(settings_path):
    answer = server.SettingsStore().read()

    assert (answer.judge, answer.judge_model) == (True, "")
    assert (answer.look_strict, answer.idle_release, answer.metrics) == (False, True, True)
