from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from runtime import vendors, wiretypes
from runtime.providers import discovery, messages, registry
from runtime.providers.custom import CustomEndpoint

MODELS = {"data": [{"id": "first-model"}, {"id": "second/model"}, {"id": "bad model"}, {"name": "no id"}]}
ACCOUNT = "groq"

class FakeClient:
    def __init__(self, payload: object = MODELS, status: int = 200) -> None:
        self.payload = payload
        self.status = status
        self.calls: list[tuple[str, dict[str, str], float | None]] = []

    def get(self, url: str, headers: dict[str, str] | None = None,
            timeout: float | None = None) -> httpx.Response:
        self.calls.append((url, headers or {}, timeout))

        return httpx.Response(self.status, json=self.payload)


def listing_for(vendor_name: str, client: FakeClient, folder: Path, api_key: str | None = None):
    return discovery.Listing(registry.vendor_for(vendor_name), client, folder, api_key)


def write_cache(folder: Path, account: str, models: object, listed_at: object,
                is_stale: bool = False) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    entry: dict[str, object] = {"at": listed_at, "models": models}
    if is_stale:
        entry["stale"] = True
    (folder / discovery.CACHE_FILE).write_text(json.dumps({account: entry}), encoding="utf-8")


def test_discovery_returns_the_ids_of_a_fake_models_reply(tmp_path: Path) -> None:
    client = FakeClient()

    models = discovery.discover(listing_for(ACCOUNT, client, tmp_path, api_key="fake"))

    assert models == ("first-model", "second/model")
    url, headers, timeout = client.calls[0]
    assert url == registry.vendor_for(ACCOUNT).base_url + "/models"
    assert headers == {"Authorization": "Bearer fake"}
    assert timeout == discovery.TIMEOUT_IN_SECONDS == 3.0


def test_a_listing_that_comes_without_a_wrapper_is_read_too(tmp_path: Path) -> None:
    client = FakeClient([{"id": "first-model", "type": "chat"}, {"id": "second/model"}])

    assert discovery.discover(listing_for("together", client, tmp_path, api_key="fake")) == ("first-model", "second/model")


@pytest.mark.parametrize("wrap", [lambda entries: entries, lambda entries: {"data": entries}])
def test_an_entry_that_is_not_a_model_does_not_lose_the_rest_of_the_listing(
        tmp_path: Path, wrap: Callable[[list[object]], object]) -> None:
    client = FakeClient(wrap([{"id": "first-model"}, None]))

    assert discovery.discover(listing_for("together", client, tmp_path, api_key="fake")) == ("first-model",)


def test_a_discovered_listing_is_remembered_in_memory(tmp_path: Path) -> None:
    client = FakeClient()

    discovery.discover(listing_for(ACCOUNT, client, tmp_path, api_key="fake"))
    again = discovery.discover(listing_for(ACCOUNT, client, tmp_path, api_key="fake"))

    assert again == ("first-model", "second/model")
    assert len(client.calls) == 1
    assert discovery.remembered(ACCOUNT, tmp_path) == again


def test_a_listing_is_kept_in_the_support_folder_for_a_day(tmp_path: Path) -> None:
    write_cache(tmp_path, ACCOUNT, ["first-model", "second/model"], time.time())

    assert discovery.remembered(ACCOUNT, tmp_path) == ("first-model", "second/model")


def test_an_expired_listing_is_not_used(tmp_path: Path) -> None:
    write_cache(tmp_path, ACCOUNT, ["first-model"], time.time() - discovery.CACHE_SECONDS - 1)

    assert discovery.remembered(ACCOUNT, tmp_path) == ()


def test_a_malformed_or_unsafe_cache_is_not_a_listing(tmp_path: Path) -> None:
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / discovery.CACHE_FILE).write_text("{not json", encoding="utf-8")
    assert discovery.remembered(ACCOUNT, broken) == ()

    unsafe = tmp_path / "unsafe"
    write_cache(unsafe, ACCOUNT, ["first-model", 7, "bad model"], time.time())
    assert discovery.remembered(ACCOUNT, unsafe) == ("first-model",)


def test_a_refused_listing_is_an_error_and_is_not_cached(tmp_path: Path) -> None:
    client = FakeClient(status=401)

    with pytest.raises(ValueError):
        discovery.discover(listing_for(ACCOUNT, client, tmp_path, api_key="fake"))

    assert discovery.remembered(ACCOUNT, tmp_path) == ()


@pytest.mark.parametrize("payload", [{}, {"data": "models"}, ["first-model"]])
def test_a_reply_that_is_not_a_model_listing_is_refused(tmp_path: Path, payload: object) -> None:
    with pytest.raises(ValueError):
        discovery.discover(listing_for(ACCOUNT, FakeClient(payload), tmp_path, api_key="fake"))


def test_the_native_wire_uses_its_own_key_header(tmp_path: Path) -> None:
    client = FakeClient()

    discovery.discover(listing_for("anthropic", client, tmp_path, api_key="fake"))

    _, headers, _ = client.calls[0]
    assert headers == {"x-api-key": "fake", "anthropic-version": discovery.ANTHROPIC_VERSION}


def test_the_native_listing_speaks_the_messages_wire_version(tmp_path: Path) -> None:
    client = FakeClient()

    discovery.discover(listing_for("anthropic", client, tmp_path, api_key="fake"))

    _, headers, _ = client.calls[0]
    assert headers["anthropic-version"] == messages.ANTHROPIC_VERSION


def test_a_local_server_is_listed_without_a_key_or_a_keychain_read(tmp_path: Path) -> None:
    client = FakeClient()

    discovery.discover(listing_for("ollama", client, tmp_path))

    assert client.calls[0][1] == {}


def test_the_custom_vendor_lists_models_at_the_endpoint_from_the_settings(tmp_path: Path) -> None:
    client = FakeClient()
    endpoint = CustomEndpoint("https://compatible.example/v1", "compatible-model")
    listing = discovery.Listing(registry.vendor_for("compatible"), client, tmp_path, "fake", endpoint)

    discovery.discover(listing)

    assert client.calls[0][0] == "https://compatible.example/v1/models"


LOCAL_ACCOUNTS = ("local", "ollama", "lmstudio", "vllm")


@pytest.mark.parametrize("account", LOCAL_ACCOUNTS)
def test_every_local_server_lists_fresh_models_on_each_request(tmp_path: Path, account: str) -> None:
    first = FakeClient({"data": [{"id": "first-model"}]})
    second = FakeClient({"data": [{"id": "second-model"}]})

    assert discovery.discover(listing_for(account, first, tmp_path)) == ("first-model",)
    assert discovery.discover(listing_for(account, second, tmp_path)) == ("second-model",)
    assert len(first.calls) == len(second.calls) == 1
    assert discovery.remembered(account, tmp_path) == ()
    assert not (tmp_path / discovery.CACHE_FILE).exists()


@pytest.mark.parametrize("account", LOCAL_ACCOUNTS)
def test_a_stale_local_cache_file_is_never_used(tmp_path: Path, account: str) -> None:
    write_cache(tmp_path, account, ["stale-model"], time.time())
    client = FakeClient({"data": [{"id": "fresh-model"}]})

    assert discovery.discover(listing_for(account, client, tmp_path)) == ("fresh-model",)
    assert discovery.remembered(account, tmp_path) == ()
    assert len(client.calls) == 1


def test_a_local_listing_ignores_a_supplied_key(tmp_path: Path) -> None:
    client = FakeClient()

    discovery.discover(listing_for("ollama", client, tmp_path, api_key="secret-key"))

    assert client.calls[0][1] == {}


def test_local_listing_client_ignores_environment_proxies() -> None:
    created: list[dict[str, object]] = []

    def factory(**options: object) -> object:
        created.append(options)
        return object()

    discovery.client_for(registry.vendor_for("ollama"), factory)

    assert created[0]["trust_env"] is False


def test_cloud_listing_client_keeps_environment_proxies() -> None:
    created: list[dict[str, object]] = []

    def factory(**options: object) -> object:
        created.append(options)
        return object()

    discovery.client_for(registry.vendor_for("groq"), factory)

    assert "trust_env" not in created[0]


def test_storing_a_new_remote_key_forgets_the_cached_listing(tmp_path: Path) -> None:
    first = FakeClient({"data": [{"id": "old-model"}]})
    discovery.discover(listing_for("groq", first, tmp_path, api_key="first-key"))
    assert discovery.remembered("groq", tmp_path) == ("old-model",)

    sent: list[object] = []
    vendors.store_key(wiretypes.KeySet("groq", "second-key"), sent.append,
                      lambda variable, value: True, lambda: wiretypes.Accounts(False, False, False),
                      folder=tmp_path)

    assert discovery.remembered("groq", tmp_path) == ()
    assert discovery.remembered_for_policy("groq", tmp_path) == ("old-model",)
    cached = json.loads((tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8"))
    assert cached["groq"]["stale"] is True
    second = FakeClient({"data": [{"id": "new-model"}]})
    assert discovery.discover(listing_for("groq", second, tmp_path, api_key="second-key")) == ("new-model",)
    assert second.calls[0][1] == {"Authorization": "Bearer second-key"}
    assert discovery.remembered("groq", tmp_path) == ("new-model",)
    cached = json.loads((tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8"))
    assert "stale" not in cached["groq"]


def test_a_stale_listing_on_disk_is_refetched_as_after_a_restart(tmp_path: Path) -> None:
    write_cache(tmp_path, ACCOUNT, ["old-model"], time.time(), is_stale=True)
    client = FakeClient({"data": [{"id": "new-model"}]})

    assert discovery.remembered(ACCOUNT, tmp_path) == ()
    assert discovery.remembered_for_policy(ACCOUNT, tmp_path) == ("old-model",)
    assert discovery.discover(listing_for(ACCOUNT, client, tmp_path, api_key="new-key")) == ("new-model",)
    assert len(client.calls) == 1
    assert discovery.remembered(ACCOUNT, tmp_path) == ("new-model",)
    cached = json.loads((tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8"))
    assert "stale" not in cached[ACCOUNT]


def test_forgetting_a_listing_marks_only_its_models_stale_in_the_cache(tmp_path: Path) -> None:
    write_cache(tmp_path, ACCOUNT, ["old-model"], time.time())

    discovery.forget(ACCOUNT, tmp_path)

    cached = json.loads((tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8"))
    assert cached[ACCOUNT]["models"] == ["old-model"]
    assert cached[ACCOUNT]["stale"] is True
    assert set(cached[ACCOUNT]) == {"at", "models", "stale"}
    assert discovery.remembered(ACCOUNT, tmp_path) == ()
    assert discovery.remembered_for_policy(ACCOUNT, tmp_path) == ("old-model",)


def test_remembering_one_account_keeps_another_accounts_stale_listing(tmp_path: Path) -> None:
    write_cache(tmp_path, ACCOUNT, ["old-model"], time.time())
    discovery.forget(ACCOUNT, tmp_path)

    discovery.discover(listing_for("gemini", FakeClient({"data": [{"id": "gemini-model"}]}),
                                   tmp_path, api_key="fake"))

    cached = json.loads((tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8"))
    assert cached[ACCOUNT]["stale"] is True
    assert cached["gemini"]["models"] == ["gemini-model"]


def test_forgetting_an_uncached_listing_creates_no_cache_file(tmp_path: Path) -> None:
    discovery.forget(ACCOUNT, tmp_path)

    assert not (tmp_path / discovery.CACHE_FILE).exists()


def test_a_cloud_cache_entry_never_stores_a_key_or_a_fingerprint_of_it(tmp_path: Path) -> None:
    client = FakeClient({"data": [{"id": "old-model"}]})
    discovery.discover(listing_for("groq", client, tmp_path, api_key="first-secret-key"))
    cached = json.loads((tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8"))

    assert set(cached["groq"]) == {"at", "models"}
    assert "first-secret-key" not in (tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8")
    assert discovery.discover(listing_for("groq", FakeClient(), tmp_path, api_key="second-secret")) == (
        "old-model",
    )


def test_a_legacy_cache_key_fingerprint_is_removed_when_the_cache_is_rewritten(tmp_path: Path) -> None:
    entry = {"at": time.time(), "key": "legacy-hash", "models": ["old-model"]}
    (tmp_path / discovery.CACHE_FILE).write_text(json.dumps({"groq": entry}), encoding="utf-8")
    discovery.discover(listing_for("gemini", FakeClient({"data": [{"id": "gemini-model"}]}), tmp_path,
                                   api_key="fake"))

    cached = json.loads((tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8"))
    assert set(cached["groq"]) == {"at", "models"}
    assert "legacy-hash" not in (tmp_path / discovery.CACHE_FILE).read_text(encoding="utf-8")
