"""The selector's two guards on an untrusted screen: the label cache and the reply check.

Both are plain functions that take the model's vectors or its parsed reply, so the tests use
fakes and never load a model (AGENTS.md rule 2).
"""
from types import SimpleNamespace

import numpy as np
import pytest

from runtime.snapshot import Element, Snapshot
from runtime.actions import VERBS, Action
from action.mlx_selector import MAX_ACTIONS, MLXSelector, validate
from action.prefilter import CACHE_MAX, gather_cached


def _fake_embed(texts, prefix):
    return np.zeros((len(texts), 1), dtype=np.float32)


def test_cache_eviction_keeps_a_requested_oldest_key():
    # At capacity, a screen that holds the oldest label next to a new one used to evict the
    # oldest before the vectors were stacked and then raise KeyError on it.
    cache = {f"old {i}": np.full(1, i, dtype=np.float32) for i in range(CACHE_MAX)}
    out = gather_cached(cache, ["old 0", "brand new"], _fake_embed, "passage: ")
    assert out.shape == (2, 1)
    assert "old 0" in cache
    assert len(cache) < CACHE_MAX + 1            # unused keys are still evicted


def test_cache_eviction_leaves_keys_the_call_does_not_use():
    cache = {f"old {i}": np.full(1, i, dtype=np.float32) for i in range(CACHE_MAX)}
    gather_cached(cache, ["brand new"], _fake_embed, "passage: ")
    assert len(cache) == CACHE_MAX + 1 - 5000


def test_a_target_outside_the_shortlist_becomes_wait():
    assert validate([Action("press", target=9)], [1, 2, 3], VERBS) == [Action("wait")]


def test_one_bad_target_discards_the_whole_reply():
    acts = [Action("press", target=1), Action("press", target=99)]
    assert validate(acts, [1], VERBS) == [Action("wait")]


def test_a_target_in_the_shortlist_is_kept():
    acts = [Action("press", target=2)]
    assert validate(acts, [1, 2, 3], VERBS) == acts


def test_an_unknown_verb_becomes_wait():
    assert validate([Action("click", target=1)], [1], VERBS) == [Action("wait")]


def test_targetless_actions_need_no_shortlist():
    acts = [Action("open_app", text="Notes"), Action("scroll", text="down"), Action("done")]
    assert validate(acts, [], VERBS) == acts


def test_a_reply_is_capped_at_three_actions():
    acts = [Action("wait") for _ in range(5)]
    assert len(validate(acts, [], VERBS)) == MAX_ACTIONS == 3


def _selector(reply: str, candidates: list[int]):
    sel = MLXSelector.__new__(MLXSelector)                     # no model, no loading
    sel.min_confidence = 0.0
    call = SimpleNamespace(confidence=1.0, candidates=candidates, errors=[])
    sel.decide = lambda *a, **k: (reply, call)
    return sel


def test_plan_runs_the_reply_through_validate():
    sel = _selector("press #99\n", [1])
    assert list(sel.plan("es", "tocá el link", None, [])) == [Action("wait")]


def test_plan_yields_a_shortlisted_target_untouched():
    sel = _selector("press #1\n", [1])
    assert [a.target for a in sel.plan("es", "tocá el link", None, [])] == [1]


def test_a_malformed_line_invalidates_the_entire_local_reply() -> None:
    selector = _selector("press #1\npress #", [1])

    assert list(selector.plan("en", "Continue", None, [])) == [Action("wait")]
    assert selector.last.errors


def _buttons() -> list[Element]:
    return [Element(index, "AXButton", "button", "Example") for index in range(1, 10)]


def test_a_visible_duplicate_missing_from_the_shortlist_invalidates_the_whole_reply() -> None:
    buttons = _buttons()
    buttons[0].label = "Start"
    selector = _selector("press #1\npress #2", list(range(1, 9)))

    assert list(selector.plan("en", "Continue", Snapshot({}, elements=buttons), [])) == [Action("wait")]


def test_a_missing_duplicate_drag_destination_also_requires_more_context() -> None:
    buttons = _buttons()
    buttons[0].label = "Start"
    selector = _selector("drag #1 #2", [1, 2])

    assert list(selector.plan("en", "Continue", Snapshot({}, elements=buttons), [])) == [Action("wait")]
    assert not selector.last.errors


def test_the_only_visible_enabled_match_survives_unavailable_duplicates() -> None:
    buttons = _buttons()
    for button in buttons[1:]:
        button.enabled = False
    buttons[-1].enabled = True
    buttons[-1].offscreen = True
    selector = _selector("press #1", [1])

    actions = list(selector.plan("en", "Continue", Snapshot({}, elements=buttons), []))
    assert [action.target for action in actions] == [1]


def test_focused_duplicate_can_be_distinguished_from_the_others() -> None:
    buttons = _buttons()
    buttons[0].focused = True
    selector = _selector("press #1", [1])

    actions = list(selector.plan("en", "Continue", Snapshot({}, elements=buttons), []))
    assert [action.target for action in actions] == [1]


@pytest.mark.parametrize(("language", "instruction"), [
    ("en", "Could you click on Polaris?"),
    ("es", "Hacé clic en Polaris"),
    ("de", "Klicke auf Polaris"),
    ("fr", "Clique sur Polaris"),
])
@pytest.mark.parametrize("line", ['open_app "Example"', 'open_path "~/Downloads"', 'open_url "https://example.org"'])
def test_a_named_button_cannot_be_replaced_with_an_external_open(
    language: str, instruction: str, line: str,
) -> None:
    selector = _selector("press #1\n" + line, [1])
    snapshot = Snapshot({}, elements=[Element(1, "AXButton", "button", "Other")])
    assert list(selector.plan(language, instruction, snapshot, [])) == [Action("wait")]


def test_an_explicit_launch_still_accepts_a_local_app_action() -> None:
    selector = _selector('open_app "Example"', [])
    actions = list(selector.plan("en", "Open Example", Snapshot({}), []))
    assert [action.line() for action in actions] == ['open_app "Example"']
