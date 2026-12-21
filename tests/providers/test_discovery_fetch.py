from __future__ import annotations

import threading
from pathlib import Path

import httpx

from runtime.providers import discovery, registry

MODELS = {"data": [{"id": "first-model"}]}
OLD_MODELS = {"data": [{"id": "old-model"}]}
NEW_MODELS = {"data": [{"id": "new-model"}]}
ACCOUNT = "groq"


def listing_for(client: object, folder: Path, api_key: str) -> discovery.Listing:
    return discovery.Listing(registry.vendor_for(ACCOUNT), client, folder, api_key)


def test_a_listing_forgotten_during_its_fetch_is_not_remembered(tmp_path: Path) -> None:
    class ForgettingClient:
        def get(self, url: str, headers: dict[str, str] | None = None,
                timeout: float | None = None) -> httpx.Response:
            discovery.forget(ACCOUNT, tmp_path)
            return httpx.Response(200, json=MODELS)

    listing = listing_for(ForgettingClient(), tmp_path, "first-key")

    assert discovery.discover(listing) == ("first-model",)
    assert discovery.remembered(ACCOUNT, tmp_path) == ()
    assert not (tmp_path / discovery.CACHE_FILE).exists()


def test_a_fetch_does_not_overwrite_or_return_another_keys_listing(tmp_path: Path) -> None:
    class ReplacingClient:
        def get(self, url: str, headers: dict[str, str] | None = None,
                timeout: float | None = None) -> httpx.Response:
            discovery.forget(ACCOUNT, tmp_path)
            discovery.discover(listing_for(FakeReply(NEW_MODELS), tmp_path, "new-key"))
            return httpx.Response(200, json=OLD_MODELS)

    listing = listing_for(ReplacingClient(), tmp_path, "old-key")

    assert discovery.discover(listing) == ("old-model",)
    assert discovery.remembered(ACCOUNT, tmp_path) == ("new-model",)


class FakeReply:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def get(self, url: str, headers: dict[str, str] | None = None,
            timeout: float | None = None) -> httpx.Response:
        return httpx.Response(200, json=self.payload)


def test_discovering_releases_the_lock_while_the_fetch_is_running(tmp_path: Path) -> None:
    entered = threading.Event()
    release = threading.Event()
    forgotten = threading.Event()

    class BlockingClient:
        def get(self, url: str, headers: dict[str, str] | None = None,
                timeout: float | None = None) -> httpx.Response:
            entered.set()
            release.wait(timeout=5)
            return httpx.Response(200, json=MODELS)

    results: list[tuple[str, ...]] = []
    worker = threading.Thread(
        target=lambda: results.append(discovery.discover(listing_for(BlockingClient(), tmp_path, "key"))),
        daemon=True,
    )
    worker.start()
    assert entered.wait(timeout=5)

    def forget() -> None:
        discovery.forget(ACCOUNT, tmp_path)
        forgotten.set()

    forgetter = threading.Thread(target=forget, daemon=True)
    forgetter.start()
    completed_during_fetch = forgotten.wait(timeout=2)
    release.set()
    worker.join(timeout=5)
    forgetter.join(timeout=5)

    assert completed_during_fetch
    assert results == [("first-model",)]
    assert discovery.remembered(ACCOUNT, tmp_path) == ()
