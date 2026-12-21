from __future__ import annotations

import copy
import json

import pytest

from tools.debug.summary import project

HOSTILE = "PRIVATE_SECRET_MARKER"


def as_json(value: object) -> str:
    return json.dumps(value, allow_nan=False, sort_keys=True)


def test_debug_projection_keeps_only_documented_allowlisted_fields() -> None:
    row = {
        "time": 1700000000.25, "event": "result", "run": "0123456789abcdef", "turn": 2,
        "step": 1, "elapsed_ms": 45.5, "verb": "press", "status": "done", "reason": "structure_focus",
        "line": f'press #1 "{HOSTILE}"', "detail": HOSTILE, "app": HOSTILE, "provider": HOSTILE,
        "nested": {"secret": HOSTILE},
    }

    projected = project("debug", row)

    assert projected == {
        "source": "debug", "time": 1700000000.25, "event": "result", "run": "0123456789abcdef",
        "turn": 2, "step": 1, "elapsed_ms": 45.5, "verb": "press", "status": "done",
        "reason": "structure_focus",
    }
    assert HOSTILE not in as_json(projected)


def test_debug_projection_drops_forged_values_and_unknown_event() -> None:
    row = {
        "time": 1.0, "event": "dispatch", "run": "0123456789ABCDEF", "turn": True, "step": -4,
        "elapsed_ms": float("nan"), "verb": "evil_verb", "status": HOSTILE,
        "reason": "structure_secret", "extra": HOSTILE,
    }

    projected = project("debug", row)

    assert projected == {"source": "debug", "time": 1.0, "event": "dispatch", "step": 0}
    assert HOSTILE not in as_json(projected)
    assert project("debug", {"time": 1.0, "event": HOSTILE}) is None


def test_debug_projection_bounds_numbers_and_accepts_every_event() -> None:
    for event in ("start", "plan", "dispatch", "result", "end"):
        projected = project("debug", {
            "time": float("inf"), "event": event, "run": "fedcba9876543210", "turn": 10 ** 100,
            "step": 2, "elapsed_ms": 10 ** 100, "verb": "key", "status": "stale",
            "reason": "watch_lost",
        })

        assert projected is not None and projected["event"] == event
        assert projected["time"] == 0.0 and projected["turn"] <= 1_000_000
        assert projected["elapsed_ms"] <= 86_400_000.0 and projected["run"] == "fedcba9876543210"
        assert projected["reason"] == "watch_lost"


def test_session_full_logging_projection_drops_private_text_and_keeps_safe_timeline() -> None:
    row = {
        "time": 1700000000.5, "lang": "en", "transcript": f"open https://example.test/{HOSTILE}",
        "answer": HOSTILE, "repeated": f'press #1 "{HOSTILE}"', "finished": True, "stopped": False,
        "refused": False, "waited": False, "error": "", "no_effect_steps": 2, "cloud_calls": 1,
        "cost_usd": 0.25, "ms_total": 1234.5, "ms_to_first_action": 40.0, "pictures": 3,
        "picture_ms": [10.0, HOSTILE, float("nan")], "settle_ms": [0.25],
        "picture_failures": ["omitted", HOSTILE, "bogus"], "judge_calls": 2, "judge_ms": 44.5,
        "judge_fallbacks": 1, "judge_objections": 1, "judge_overruled": 1, "early_done": True,
        "stale_kept": 1, "stale_dropped": 2, "sent_again": 1, "actions_at_fresh_replan": 2,
        "actions": [
            {"line": f'press #12 "{HOSTILE}"', "status": "done", "kind": "button", "ms": 100.0,
             "t": 27.5, "detail": HOSTILE, "label": HOSTILE, "app": HOSTILE},
            {"line": "key enter", "status": "done", "kind": "textfield", "ms": 0.0, "t": -1.5},
            {"line": "key cmd+v", "status": "failed", "kind": HOSTILE, "detail": HOSTILE},
            {"line": f'type "{HOSTILE}"', "status": "done", "stale_reason": "content"},
            {"line": HOSTILE, "status": HOSTILE, "kind": HOSTILE, "stale_reason": HOSTILE},
            "not a mapping",
        ],
        "brain_calls": [
            {"provider": HOSTILE, "model": HOSTILE, "text": HOSTILE, "route": HOSTILE,
             "ms_first_line": 88.0, "ms_total": 900.0, "prompt_tokens": 10, "completion_tokens": 5,
             "cost_usd": 0.01, "cached_tokens": 4, "elements_sent": 12, "elements_dropped": 3,
             "picture_omitted": True, "cut": True, "tier": "fast"},
            {"provider": HOSTILE, "model": HOSTILE, "text": HOSTILE},
        ],
    }

    projected = project("session", row)
    text = as_json(projected)

    assert projected["source"] == "session" and projected["time"] == 1700000000.5
    assert projected["status"] == "finished" and projected["finished"] is True and "error" not in projected
    assert projected["judge_calls"] == 2 and projected["judge_ms"] == 44.5
    assert projected["judge_fallbacks"] == 1 and projected["early_done"] is True
    assert projected["cloud_calls"] == 1 and projected["ms_total"] == 1234.5
    assert projected["pictures"] == 3 and projected["picture_failures"] == ["omitted"]
    assert projected["picture_ms"] == [10.0] and projected["picture_ms_count"] == 3
    assert projected["settle_ms"] == [0.25]
    assert projected["call_count"] == 2 and len(projected["brain_calls"]) == 1
    call = projected["brain_calls"][0]
    assert call["ms_total"] == 900.0 and call["elements_dropped"] == 3 and call["tier"] == "fast"
    assert projected["picture_omitted"] == 1 and projected["cut"] == 1
    assert projected["elements_dropped"] == 3 and projected["elements_sent"] == 12
    assert projected["step_count"] == 6 and len(projected["actions"]) == 5
    first, second, third, fourth, forged = projected["actions"]
    assert first == {"status": "done", "verb": "press", "kind": "button", "ms": 100.0, "t": 27.5}
    assert second == {"status": "done", "verb": "key", "key": "enter", "kind": "textfield", "ms": 0.0, "t": -1.5}
    assert third == {"status": "failed", "verb": "key"}
    assert fourth == {"status": "done", "verb": "type", "stale_reason": "content"}
    assert forged == {"status": "unknown"}
    for secret in (HOSTILE, "example.test", "password"):
        assert secret not in text


@pytest.mark.parametrize(("error", "category"), [
    ("the task stopped because it repeated actions without progress", "no_progress"),
    ("the requested result could not be verified", "unverifiable"),
    ("the requested goal is not visible on this screen", "unobservable"),
    ("no action in 3 rounds", "idle_rounds"), ("nothing changed while waiting", "idle_rounds"),
    ("the request reached its time limit of 600 seconds", "time_limit"),
    ("the request reached its cost limit of 0.5 dollars", "cost_limit"),
    ("the request reached its time or cost limit", "spent"),
    ("the request reached its action limit", "step_limit"),
    ("the request carried an unmasked secret", "unmasked_secret"),
    ("the app in front is not answering", "unresponsive"), ("its window was closed", "window_closed"),
    ("the reply could not be shown (failed)", "reply_failed"),
    (f"{HOSTILE} error text", "unknown"), ({"secret": HOSTILE}, "unknown"),
])
def test_session_error_constants_map_to_fixed_categories(error: object, category: str) -> None:
    projected = project("session", {"time": 1.0, "error": error})

    assert projected is not None and projected["error"] == category and projected["status"] == "error"
    assert HOSTILE not in as_json(projected)


def test_session_stopped_and_refused_flags_choose_fixed_status() -> None:
    stopped = project("session", {"time": 1.0, "stopped": True, "error": ""})
    refused = project("session", {"time": 1.0, "refused": True})
    waiting = project("session", {"time": 1.0, "waited": True})
    incomplete = project("session", {"time": 1.0})

    assert stopped == {"source": "session", "time": 1.0, "status": "stopped", "stopped": True}
    assert refused["status"] == "refused" and waiting["status"] == "waited"
    assert incomplete["status"] == "incomplete"


def test_session_derives_action_verb_from_line_only_when_allowlisted() -> None:
    row = {"time": 1.0, "actions": [
        {"line": f'press #1 "{HOSTILE}"', "status": "done"},
        {"verb": HOSTILE, "line": "scroll down", "status": "done"},
        {"verb": HOSTILE, "line": HOSTILE, "status": "done"},
        {"line": "key delete", "status": "done"}, {"line": "key delete extra", "status": "done"},
        {"line": "key cmd+delete", "status": "done"}, {"line": " " * 300 + "press", "status": "done"},
    ]}

    actions = project("session", row)["actions"]

    assert actions[0]["verb"] == "press" and actions[1]["verb"] == "scroll" and "verb" not in actions[2]
    assert actions[3]["key"] == "delete"
    assert "key" not in actions[4] and "key" not in actions[5] and "verb" not in actions[6]
    assert HOSTILE not in as_json(actions)


def test_decisions_projection_keeps_route_did_and_safe_steps_only() -> None:
    row = {
        "time": 1700000001.0, "route": "cloud+look", "did": True, "intent": "task", "mode": "always",
        "local_did": False, "followup": True, "draft": True, "draft_calls": 2, "local_draft": False,
        "outcome": False, "front": f"com.example.{HOSTILE}",
        "lines": ["press:done", "key:failed", f"evil:{HOSTILE}", f"press:{HOSTILE}", "type #1:done",
                  "open_url:done"],
        "deixis": {"resolved": 2, "time": "exact", "target": HOSTILE}, "reason": HOSTILE,
        "words": 9, "confidence": 0.9,
    }

    projected = project("decisions", row)

    assert projected == {
        "source": "decisions", "time": 1700000001.0, "route": "cloud+look", "intent": "task",
        "mode": "always", "did": True, "local_did": False, "followup": True, "draft": True,
        "draft_calls": 2, "local_draft": False, "outcome": False, "step_count": 6,
        "steps": [{"verb": "press", "status": "done"}, {"verb": "key", "status": "failed"},
                  {"verb": "press", "status": "unknown"}, {"verb": "open_url", "status": "done"}],
        "deixis": {"resolved": 2, "time": "exact"}, "reason": "unknown",
    }
    assert HOSTILE not in as_json(projected)


def test_decisions_ignored_rows_and_forged_values_stay_fixed_codes() -> None:
    valid = project("decisions", {"time": 2.0, "ignored": "not addressed", "reason": "the judge failed",
                                  "mode": "always"})
    forged = project("decisions", {
        "time": 2.0, "route": HOSTILE, "ignored": HOSTILE, "reason": HOSTILE, "mode": HOSTILE,
        "did": "yes", "lines": [HOSTILE, 3, None],
    })

    assert valid == {"source": "decisions", "time": 2.0, "mode": "always",
                     "ignored": "not_addressed", "reason": "judge_failed"}
    assert forged == {"source": "decisions", "time": 2.0, "ignored": "unknown", "reason": "unknown",
                      "steps": [], "step_count": 3}
    assert HOSTILE not in as_json(forged)


def test_usage_projection_keeps_timing_counts_and_flags_without_model_or_provider() -> None:
    row = {
        "t": 1700000000.15, "lang": "es", "provider": f"provider {HOSTILE}",
        "model": f"model {HOSTILE}", "routing": "nitro", "picture": True, "cloud": True,
        "prompt_tokens": 100, "completion_tokens": 20, "cost_usd": 0.02, "ms_first_token": 120.5,
        "ms_first_line": 200.0, "ms_total": 450.25, "cached_tokens": 10, "elements_sent": 30,
        "elements_dropped": 4, "picture_omitted": False, "cut": True, "tier": "fast",
    }

    projected = project("usage", row)

    assert projected == {
        "source": "usage", "time": 1700000000.15, "routing": "nitro", "tier": "fast",
        "picture": True, "cloud": True, "picture_omitted": False, "cut": True, "prompt_tokens": 100,
        "completion_tokens": 20, "cached_tokens": 10, "elements_sent": 30, "elements_dropped": 4,
        "ms_first_token": 120.5, "ms_first_line": 200.0, "ms_total": 450.25, "cost_usd": 0.02,
    }
    assert HOSTILE not in as_json(projected)


def test_usage_projection_handles_older_fields_and_hostile_numbers() -> None:
    projected = project("usage", {
        "time": 5.0, "routing": HOSTILE, "tier": HOSTILE, "picture": 1, "prompt_tokens": True,
        "ms_total": float("inf"), "ms_first_line": -3.0, "cost_usd": 10 ** 100,
        "provider": HOSTILE, "model": HOSTILE,
    })

    assert projected["time"] == 5.0 and projected["ms_first_line"] == 0.0
    assert projected["cost_usd"] == 1000.0
    assert "ms_total" not in projected and "prompt_tokens" not in projected and "picture" not in projected
    assert HOSTILE not in as_json(projected)


def test_project_rejects_malformed_rows_without_throwing_or_mutating() -> None:
    assert project("other", {"time": 1.0}) is None
    assert project("session", []) is None and project("usage", None) is None
    assert project("debug", None) is None
    row = {
        "time": "not a number",
        "actions": [None, 3, "text", {"line": 5, "status": [], "kind": {}, "ms": "slow"}],
        "brain_calls": [None, 3, {"provider": HOSTILE}], "picture_ms": "not a list",
    }
    before = copy.deepcopy(row)

    projected = project("session", row)

    assert projected["time"] == 0.0 and projected["actions"] == [{"status": "unknown"}]
    assert projected["call_count"] == 3 and projected["brain_calls"] == []
    assert projected["status"] == "incomplete" and row == before
    assert HOSTILE not in as_json(projected)


def test_project_bounds_large_inputs_and_ignores_cyclic_values() -> None:
    row = {"time": 1.0, "actions": [{"line": "press #1", "status": "done", "ms": i} for i in range(5000)],
           "brain_calls": [{"ms_total": index} for index in range(5000)]}

    projected = project("session", row)

    assert len(projected["actions"]) == 200 and projected["step_count"] == 5000
    assert len(projected["brain_calls"]) == 200 and projected["call_count"] == 5000
    assert len(as_json(projected)) < 100_000
    cyclic = {"time": 2.0, "actions": []}
    cyclic["actions"].append(cyclic)

    safe = project("session", cyclic)

    assert safe is not None and safe["step_count"] == 1 and as_json(safe)
