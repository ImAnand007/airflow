import json
from pathlib import Path

from runtime import plancache
from tests.planning.test_plancache import FakeClock, cache_at, done


def test_filler_alone_does_not_teach_a_plan(tmp_path: Path) -> None:
    cache = cache_at(tmp_path, clock=FakeClock())
    assert cache.learn("che, por favor", "x.com", "es", [done("press #1")], None, "https://x.com/me") is None


def test_a_stored_empty_key_never_replays(tmp_path: Path) -> None:
    entry = {"request": "", "place": "x.com", "lang": "es", "kind": "url",
             "url": "https://x.com/me", "last": "2026-01-01"}
    data = {"version": plancache.VERSION, "plans": [entry]}
    (tmp_path / "plans.json").write_text(json.dumps(data), encoding="utf-8")

    assert cache_at(tmp_path, clock=FakeClock()).lookup("por favor", "x.com", "es") is None
