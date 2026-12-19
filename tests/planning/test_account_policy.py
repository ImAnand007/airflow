from pathlib import Path

from runtime import cloud
from runtime.intelligence.policy import MODELS, Policy
from runtime.intelligence.ranking import preferred
from runtime.metrics import Event, Store


def test_account_and_local_only_consent_are_saved_together(tmp_path: Path) -> None:
    settings = str(tmp_path / "settings.json")
    cloud.choose_account("gemini", settings, enabled=False)

    assert cloud.planner_name({}, settings) == "gemini"
    assert not cloud.allowed({}, settings, lambda: True)

    cloud.choose_account("none", settings, enabled=True)
    assert not cloud.allowed({}, settings, lambda: True)


def test_disabled_metrics_or_explicit_model_never_trigger_adaptive_routing(tmp_path: Path) -> None:
    path = tmp_path / "usage.sqlite3"
    store = Store(path)
    first, second, other_vendor = MODELS["key"][:3]
    for _ in range(6):
        for name, latency in ((first, 200), (second, 120), (other_vendor, 20)):
            store.record(Event("model", "openrouter", name, first_ms=latency, cost_usd=0.01))

    assert preferred(path, "key", Policy(primary="key")) == second
    assert preferred(path, "key", Policy(primary="key", model=first)) == first
    assert preferred(path, "key", Policy(primary="key", profile="fast")) == first
    store.set_enabled(False)
    assert preferred(path, "key", Policy(primary="key")) is None


def test_a_faster_but_costlier_model_does_not_win_automatically(tmp_path: Path) -> None:
    store = Store(tmp_path / "usage.sqlite3")
    first, second = MODELS["gemini"][0], MODELS["gemini"][-1]
    for _ in range(6):
        store.record(Event("model", "gemini", first, first_ms=200, cost_usd=0.01))
        store.record(Event("model", "gemini", second, first_ms=50, cost_usd=0.03))
    assert preferred(store.path, "gemini", Policy(primary="gemini")) is None


def test_database_links_cannot_redirect_history_or_change_target_permissions(tmp_path: Path) -> None:
    target = tmp_path / "other"
    target.write_bytes(b"unrelated")
    target.chmod(0o644)
    path = tmp_path / "usage.sqlite3"
    path.symlink_to(target)
    assert not Store(path).record(Event("command", "rules"))
    assert target.stat().st_mode & 0o777 == 0o644
    assert target.read_bytes() == b"unrelated"
