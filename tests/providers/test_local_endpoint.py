from __future__ import annotations

import pytest

from runtime import __main__ as cli
from runtime.local_endpoint import is_trusted_local_endpoint, local_base_url, make_http_client
from runtime.planner import BrainError, ChatBrain


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8177/v1",
        "https://127.0.0.1:8177/v1",
        "http://127.0.0.2:8177/v1",
        "http://localhost:8177/v1",
        "http://LOCALHOST:8177/v1",
        "http://[::1]:8177/v1",
        "http://127.0.0.1/v1/",
    ],
)
def test_trusted_local_endpoint_accepts_loopback_http_urls(url: str) -> None:
    assert is_trusted_local_endpoint(url)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://example.com/v1",
        "http://192.168.1.10:8177/v1",
        "http://localhost.example.com/v1",
        "http://127.0.0.1.evil.com/v1",
        "http://127.1/v1",
        "http://2130706433/v1",
        "http://0x7f000001/v1",
        "http://0177.0.0.1/v1",
        "http://127.0.0.1:0/v1",
        "http://127.0.0.1:70000/v1",
        "http://127.0.0.1:notaport/v1",
        "file:///tmp/local.sock",
        "ftp://127.0.0.1/v1",
        "http:///v1",
        "http://localhost:8177@evil.com/v1",
        "http://evil.com@localhost:8177/v1",
        "http://user:pass@127.0.0.1:8177/v1",
        "http://:pass@127.0.0.1:8177/v1",
        "http://@127.0.0.1:8177/v1",
        "http://127.0.0.1:8177\\@evil.com/v1",
        "http://evil.com\\@127.0.0.1:8177/v1",
        "http://127.0.0.1\\evil/v1",
        "http://127.0.0.1:8177/v1\n",
        "http://127.0.0.1:8177/v1\r",
        "http://127.0.0.1\t@evil.com/v1",
        " http://127.0.0.1:8177/v1",
        "http://127.0.0.1:8177/v1 ",
        "http://127.0.0.1/\x00/v1",
        "http://127.0.0.1/\x7f/v1",
        "http://127%2e0%2e0%2e1:8177/v1",
        "http://１２７.０.０.１:8177/v1",
        "http://127.0.0.1\u200b:8177/v1",
    ],
)
def test_untrusted_local_endpoint_refuses_remote_credential_and_ambiguous_forms(url: str) -> None:
    assert not is_trusted_local_endpoint(url)


def test_local_base_url_strips_only_a_trailing_slash() -> None:
    assert local_base_url("http://127.0.0.1:8177/v1/", False) == "http://127.0.0.1:8177/v1"


def test_local_base_url_refuses_untrusted_local_endpoint_with_injected_error() -> None:
    with pytest.raises(BrainError, match="loopback"):
        local_base_url("https://example.com/v1", False, BrainError)


def test_cloud_base_url_keeps_remote_custom_endpoint() -> None:
    assert local_base_url("https://custom.example/v1/", True) == "https://custom.example/v1"


def test_local_http_client_disables_environment_proxies_without_network() -> None:
    created: list[dict[str, object]] = []

    def factory(**options: object) -> object:
        created.append(options)
        return object()

    make_http_client(30.0, False, factory)

    assert len(created) == 1
    assert created[0]["timeout"] == 30.0
    assert created[0]["trust_env"] is False
    assert created[0]["limits"].keepalive_expiry == 30.0


def test_cloud_http_client_leaves_environment_proxies_enabled() -> None:
    created: list[dict[str, object]] = []

    def factory(**options: object) -> object:
        created.append(options)
        return object()

    make_http_client(30.0, True, factory)

    assert len(created) == 1
    assert "trust_env" not in created[0]


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/v1",
        "http://user:pass@127.0.0.1:8177/v1",
        "http://127.0.0.1:8177\\@evil.com/v1",
        "http://127.0.0.1:8177/v1\n",
    ],
)
def test_local_chat_brain_refuses_untrusted_endpoint(url: str) -> None:
    with pytest.raises(BrainError, match="loopback"):
        ChatBrain(provider="local", base_url=url)


def test_local_chat_brain_normalizes_loopback_endpoint() -> None:
    brain = ChatBrain(provider="local", base_url="http://127.0.0.1:8177/v1/")
    try:
        assert brain.base_url == "http://127.0.0.1:8177/v1"
    finally:
        brain.http.close()


def test_cloud_chat_brain_keeps_custom_remote_endpoint() -> None:
    brain = ChatBrain(provider="openrouter", base_url="https://custom.example/v1/", api_key="test")
    try:
        assert brain.base_url == "https://custom.example/v1"
    finally:
        brain.http.close()


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/v1",
        "http://127.0.0.1:8177\\@evil.com/v1",
        "http://127.0.0.1:8177/v1\n",
    ],
)
def test_cli_dry_run_blocks_untrusted_local_endpoint(
    monkeypatch: pytest.MonkeyPatch,
    url: str,
) -> None:
    monkeypatch.setenv("FREEFALL_BASE_URL", url)

    assert cli._dry_run_brain_error("local") == cli._DRY_RUN_BRAIN_ERROR


def test_cli_dry_run_accepts_loopback_local_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_BASE_URL", "http://127.0.0.1:8177/v1")

    assert cli._dry_run_brain_error("local") is None
