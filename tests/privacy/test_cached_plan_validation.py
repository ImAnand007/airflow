import json
from datetime import datetime, timezone
from pathlib import Path

from runtime import plancache

START = datetime(2026, 1, 1, tzinfo=timezone.utc)


class FixedClock:
    def __call__(self) -> datetime:
        return START


class CountingPlanCache(plancache.PlanCache):
    validations: int = 0

    def _is_valid(self, plan: plancache.Plan) -> bool:
        self.validations += 1
        return super()._is_valid(plan)


def entry(request: str, **extra: object) -> dict[str, object]:
    data: dict[str, object] = {
        "request": request,
        "place": "github.com",
        "lang": "en",
        "kind": "url",
        "app": "com.apple.Safari",
        "made": "2026-01-01",
        "last": "2026-01-01",
    }
    data.update(extra)
    return data


def cache_with(tmp_path: Path, plans: list[dict[str, object]]) -> CountingPlanCache:
    path = tmp_path / "plans.json"
    path.write_text(json.dumps({"version": plancache.VERSION, "plans": plans}), encoding="utf-8")
    return CountingPlanCache(str(path), clock=FixedClock())


def test_a_lookup_miss_validates_no_stored_plan(tmp_path: Path) -> None:
    plans = [entry(f"request {number}", url=f"https://github.com/{number}") for number in range(30)]
    cache = cache_with(tmp_path, plans)

    assert cache.lookup("another request", "github.com", "en", "com.apple.Safari") is None
    assert cache.validations == 0


def test_a_lookup_hit_validates_only_the_matching_plan(tmp_path: Path) -> None:
    plans = [entry(f"request {number}", url=f"https://github.com/{number}") for number in range(30)]
    plans.append(entry("go to my profile", url="https://github.com/me"))
    cache = cache_with(tmp_path, plans)

    plan = cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari")

    assert plan is not None and plan.url == "https://github.com/me"
    assert cache.validations == 1


def test_lookup_drops_an_expired_matching_plan(tmp_path: Path) -> None:
    expired = entry("go to my profile", url="https://github.com/me", last="2025-01-01")
    cache = cache_with(tmp_path, [expired])

    assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None
    assert cache.validations == 1

    cache.validations = 0

    assert cache.items() == []
    assert cache.validations == 0


def test_lookup_drops_a_malformed_matching_plan(tmp_path: Path) -> None:
    malformed = entry("go to my profile", kind="lines", lines=["press #3"])
    cache = cache_with(tmp_path, [malformed])

    assert cache.lookup("go to my profile", "github.com", "en", "com.apple.Safari") is None
    assert cache.validations == 1

    cache.validations = 0

    assert cache.items() == []
    assert cache.validations == 0


def test_items_prunes_stale_plans_and_keeps_lru_order(tmp_path: Path) -> None:
    plans = [
        entry("first", url="https://github.com/first"),
        entry("expired", url="https://github.com/expired", last="2025-01-01"),
        entry("malformed", kind="lines", lines=["press #3"]),
        entry("last", url="https://github.com/last"),
    ]
    cache = cache_with(tmp_path, plans)

    shown = cache.items()

    assert [plan.request for plan in shown] == ["first", "last"]


def test_a_write_never_persists_stale_plans(tmp_path: Path) -> None:
    path = tmp_path / "plans.json"
    plans = [
        entry("stale", url="https://github.com/stale", last="2025-01-01"),
        entry("safe", url="https://github.com/safe"),
    ]
    path.write_text(json.dumps({"version": plancache.VERSION, "plans": plans}), encoding="utf-8")
    cache = CountingPlanCache(str(path), clock=FixedClock())

    cache.learn("nueva nota", "com.apple.Notes", "es",
                [{"line": 'open_app "Notes"', "status": "done"}], None, None)

    stored = json.loads(path.read_text(encoding="utf-8"))
    assert [plan["request"] for plan in stored["plans"]] == ["safe", "nueva nota"]
