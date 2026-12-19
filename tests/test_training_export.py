"""The training export: recall counted on target-bearing examples, and a publish that scans first.

`training.build` and `training.public` are never run here (AGENTS.md rule 1): the recall and the
staging publish are pure functions over made-up rows, and the publish writes only inside pytest's
own temporary directory.
"""
from __future__ import annotations

import json
import os
import re

from training import public as pub
from training.build import shortlist_recall


def test_recall_counts_only_examples_that_name_a_target():
    golds = [(), (3,), (7, 8), ()]
    hits = [True, True, False, True]
    hits_n, targets = shortlist_recall(golds, hits)
    assert targets == 2
    assert hits_n == 1


def test_recall_of_no_target_bearing_example_is_zero_of_zero():
    assert shortlist_recall([(), ()], [True, True]) == (0, 0)


def test_a_clean_export_is_staged_then_published(tmp_path):
    out = tmp_path / "public"
    rx = re.compile("secret")
    files = {"selector.train.jsonl": [{"say": "abrí notas", "completion": "done"}]}

    hits, size = pub.stage_and_publish(files, "== settings\nbutton: Ok\n", rx, str(out))

    assert hits == []
    assert size > 0
    with open(out / "selector.train.jsonl", encoding="utf-8") as f:
        assert json.loads(f.readline()) == files["selector.train.jsonl"][0]
    assert (out / "AUDIT.txt").read_text(encoding="utf-8") == "== settings\nbutton: Ok\n"
    assert not (tmp_path / "public.staging").exists()


def test_a_hit_publishes_nothing(tmp_path):
    out = tmp_path / "public"
    rx = re.compile("secret")
    files = {"selector.train.jsonl": [{"messages": [{"role": "user", "content": "hola SECRET"}]}]}

    hits, _ = pub.stage_and_publish(files, "", rx, str(out))

    assert hits == ["secret"]
    assert not out.exists()
    assert not (tmp_path / "public.staging").exists()


def test_the_scan_covers_every_field_of_every_row(tmp_path):
    out = tmp_path / "public"
    rx = re.compile("secret")
    files = {"heldout.es.jsonl": [{"say": "abrí notas", "messages": [{"content": "no secret here"}],
                                   "candidates": [1, 2]}]}

    hits, _ = pub.stage_and_publish(files, "", rx, str(out))

    assert hits == ["secret"]
    assert not out.exists()


def test_the_human_review_file_is_scanned_too(tmp_path):
    out = tmp_path / "public"
    rx = re.compile("/users/")
    files = {"selector.train.jsonl": [{"say": "abrí notas"}]}

    hits, _ = pub.stage_and_publish(files, "== settings\nrow: /Users/ana/Documents\n", rx, str(out))

    assert hits == ["/users/"]
    assert not out.exists()


def test_staging_is_removed_when_a_previous_run_left_one(tmp_path):
    out = tmp_path / "public"
    staging = tmp_path / "public.staging"
    staging.mkdir()
    (staging / "stale.jsonl").write_text('{"say": "old"}\n', encoding="utf-8")

    hits, _ = pub.stage_and_publish({"selector.train.jsonl": [{"say": "abrí notas"}]}, "", re.compile("zzz"), str(out))

    assert hits == []
    assert os.path.exists(out / "selector.train.jsonl")
    assert not staging.exists()
    assert not (out / "stale.jsonl").exists()
