from __future__ import annotations

import shutil

import pytest

from runtime import models


class RecordingClient:
    def __init__(self) -> None:
        self.calls = 0

    def stream(self, *args: object, **kwargs: object) -> object:
        self.calls += 1
        raise FetchAttemptedError


class FetchAttemptedError(RuntimeError):
    pass


@pytest.fixture
def world(tmp_path, monkeypatch):
    source = tmp_path / "source" / "selector"
    source.mkdir(parents=True)
    (source / "weights.bin").write_bytes(b"weights")
    (source / "config.json").write_text("{}", encoding="utf-8")
    build = tmp_path / "build"
    (build / "data").mkdir(parents=True)
    models.write_lock({"selector": str(source)}, str(build / "data" / "models.lock.json"))
    (build / "data" / "models.yaml").write_text('base_url: "https://models.example.test"\n', encoding="utf-8")
    monkeypatch.setattr(models, "ROOT", str(build))
    monkeypatch.setattr(models, "LOCK", str(build / "data" / "models.lock.json"))
    monkeypatch.setattr(models, "CONFIG", str(build / "data" / "models.yaml"))
    monkeypatch.setenv("FREEFALL_MODELS", str(tmp_path / "machine"))
    monkeypatch.setenv("FREEFALL_MODELS_URL", "https://models.example.test")
    monkeypatch.delenv("FREEFALL_MODELS_OFFLINE", raising=False)
    monkeypatch.delenv("CHE_MODELS_OFFLINE", raising=False)
    return {"source": source, "build": build, "machine": tmp_path / "machine"}


def test_offline_missing_pack_raises_a_stable_error_without_a_url_or_path(world, monkeypatch) -> None:
    monkeypatch.setenv("FREEFALL_MODELS_OFFLINE", "1")
    client = RecordingClient()

    with pytest.raises(models.ModelsError) as error:
        models.ensure(client=client)

    message = str(error.value)
    assert message == models.OFFLINE_MISSING_MESSAGE
    assert "https://" not in message
    assert str(world["machine"]) not in message
    assert "/" not in message
    assert client.calls == 0
    assert not world["machine"].exists()


def test_offline_uses_an_existing_fetched_pack_without_fetching(world, monkeypatch) -> None:
    shutil.copytree(world["source"], world["machine"] / "selector")
    monkeypatch.setenv("FREEFALL_MODELS_OFFLINE", "1")
    client = RecordingClient()

    assert models.ensure(client=client) == []
    assert client.calls == 0


def test_offline_uses_an_existing_checkout_pack_without_fetching(world, monkeypatch) -> None:
    local = world["build"] / "models" / "selector"
    local.mkdir(parents=True)
    (local / "weights.bin").write_bytes(b"local")
    monkeypatch.setenv("FREEFALL_MODELS_OFFLINE", "1")
    client = RecordingClient()

    assert models.ensure(client=client) == []
    assert client.calls == 0


def test_legacy_models_offline_variable_still_blocks_fetching(world, monkeypatch) -> None:
    monkeypatch.setenv("CHE_MODELS_OFFLINE", "1")
    client = RecordingClient()

    with pytest.raises(models.ModelsError) as error:
        models.ensure(client=client)

    assert str(error.value) == models.OFFLINE_MISSING_MESSAGE
    assert client.calls == 0


@pytest.mark.parametrize("new_value", ["0", ""])
def test_new_models_offline_variable_wins_over_the_legacy_one(world, monkeypatch, new_value) -> None:
    monkeypatch.setenv("FREEFALL_MODELS_OFFLINE", new_value)
    monkeypatch.setenv("CHE_MODELS_OFFLINE", "1")
    client = RecordingClient()

    with pytest.raises(FetchAttemptedError):
        models.ensure(client=client)

    assert client.calls == 1


def test_default_without_models_offline_still_attempts_a_fetch(world) -> None:
    client = RecordingClient()

    with pytest.raises(FetchAttemptedError):
        models.ensure(client=client)

    assert client.calls == 1


@pytest.mark.parametrize(
    ("setting", "expected_block"),
    [
        ("1", True),
        ("true", True),
        ("YES", True),
        ("on", True),
        ("0", False),
        ("false", False),
        ("", False),
    ],
)
def test_models_offline_reads_common_true_and_false_values(
    world,
    monkeypatch,
    setting: str,
    expected_block: bool,
) -> None:
    monkeypatch.setenv("FREEFALL_MODELS_OFFLINE", setting)
    client = RecordingClient()

    if expected_block:
        with pytest.raises(models.ModelsError):
            models.ensure(client=client)
        assert client.calls == 0
    else:
        with pytest.raises(FetchAttemptedError):
            models.ensure(client=client)
        assert client.calls == 1
