"""Saved screens: a Snapshot without its live handles, as JSON in data/screens/.

These files stay on the Mac (git-ignored): they hold whatever was visible, including the
user's own content. Only `Snapshot.serialize(private=True)` is ever sent to a teacher model.
"""
from __future__ import annotations

import glob
import json
import os
from dataclasses import fields

from runtime.axtree import ROOT, Element, Snapshot

DIR = os.path.join(ROOT, "data", "screens")
# One shape for training and for the local selector at run time, so both see the same thing.
COMPACT = {"max_elements": 140, "max_menu": 60, "max_texts": 12}


def save(snap: Snapshot, sid: str, split: str, source: dict) -> str:
    os.makedirs(DIR, exist_ok=True)
    keep = [f.name for f in fields(Element) if f.name not in ("handle", "frame")]     # never copy live handles
    els = [{k: getattr(e, k) for k in keep} for e in snap.elements]
    path = os.path.join(DIR, sid + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"id": sid, "split": split, "source": source,
                   "app": {k: snap.app.get(k, "") for k in ("name", "bundle_id")},
                   "window": snap.window, "texts": snap.texts, "elements": els}, f, ensure_ascii=False)
    return path


def load(path_or_id: str) -> tuple[dict, Snapshot]:
    path = path_or_id if path_or_id.endswith(".json") else os.path.join(DIR, path_or_id + ".json")
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    snap = Snapshot(app=d["app"], window=d["window"], texts=d["texts"],
                    elements=[Element(**e) for e in d["elements"]])
    return d, snap


def all_screens() -> list[tuple[dict, Snapshot]]:
    return [load(p) for p in sorted(glob.glob(os.path.join(DIR, "*.json")))]
