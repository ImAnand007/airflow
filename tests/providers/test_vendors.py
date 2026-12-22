from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from runtime import settingslive, vendors, wiretypes
from runtime.planner import PROVIDERS, BrainError, ChatBrain
from runtime.providers import registry
from runtime.providers.custom import CustomEndpoint
from runtime.providers.generic import ChatProvider
from runtime.providers.schema import Vendor

from tests.support.template_server import does_not_know_templates

STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'
VENDORS = registry.vendors()
CHAT_VENDORS = tuple(vendor for vendor in VENDORS if vendor.wire == "chat")
CUSTOM = CustomEndpoint("https://compatible.example/v1", "compatible-model")


@pytest.fixture(autouse=True)
def clear_model_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("FREEFALL_MODEL", "CHE_MODEL", "FREEFALL_BASE_URL", "CHE_BASE_URL"):
        monkeypatch.delenv(name, raising=False)


def plan_with(provider: ChatProvider) -> httpx.Request:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        unknown = does_not_know_templates(request)
        if unknown is not None:
            return unknown
        requests.append(request)

        return httpx.Response(200, text=STREAM)

    brain = provider.brain()
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        list(brain.plan("en", "run", None, []))
    finally:
        brain.http.close()

    assert len(requests) == 1
    return requests[0]


def endpoint_for(vendor: Vendor) -> CustomEndpoint | None:
    return CUSTOM if vendor.reads_endpoint_from_settings else None


@pytest.mark.parametrize("vendor", CHAT_VENDORS, ids=lambda vendor: vendor.name)
def test_every_chat_vendor_builds_a_brain_with_a_key_and_a_transport(vendor: Vendor) -> None:
    provider = ChatProvider(vendor, model="test-model", api_key="fake", endpoint=endpoint_for(vendor))

    request = plan_with(provider)
    body = json.loads(request.content)

    assert str(request.url) == (vendor.base_url or CUSTOM.base_url) + "/chat/completions"
    assert body["model"] == "test-model"
    assert body["stream"] is True
    if vendor.cloud and not vendor.reads_endpoint_from_settings:
        assert request.headers["Authorization"] == "Bearer fake"


@pytest.mark.parametrize("vendor", VENDORS, ids=lambda vendor: vendor.name)
def test_every_vendor_is_usable_with_its_key_and_local_vendors_without_one(vendor: Vendor) -> None:
    stored = (lambda name: name == vendor.key_env) if vendor.key_env else (lambda name: False)

    assert ChatProvider(vendor, stored=stored).usable() is True
    assert ChatProvider(vendor, stored=lambda name: False).usable() is (vendor.key_env is None)


def test_a_local_vendor_needs_no_key_and_no_model_of_its_own() -> None:
    vendor = registry.vendor_for("ollama")

    assert ChatProvider(vendor, stored=lambda name: False).usable() is True
    with pytest.raises(BrainError) as raised:
        ChatProvider(vendor, model=None).brain()

    assert "no model chosen" in str(raised.value)


@pytest.mark.parametrize(("name", "model", "key_name"), [
    ("openrouter", "deepseek/deepseek-v4.1-flash-1214:nitro", "OPENROUTER_API_KEY"),
    ("gemini", "gemini-3.1-flash-lite", "GEMINI_API_KEY"),
    ("vercel", "google/gemini-3.1-flash-lite", "AI_GATEWAY_API_KEY"),
])
def test_the_three_existing_accounts_keep_their_endpoint_and_model(name: str, model: str, key_name: str) -> None:
    vendor = registry.vendor_for(name)
    provider = ChatProvider(vendor, api_key="fake", stored=lambda name: False)

    request = plan_with(provider)
    body = json.loads(request.content)

    assert str(request.url) == vendor.base_url + "/chat/completions"
    assert body["model"] == model
    assert provider.usable() is False
    assert ChatProvider(vendor, stored=lambda key: key == key_name).usable() is True
    assert ChatProvider(vendor, stored=lambda key: key == "OPENROUTER_API_KEY").usable() is (
        key_name == "OPENROUTER_API_KEY"
    )


def test_a_stored_key_makes_the_key_account_usable() -> None:
    vendor = registry.vendor_for("openrouter")

    assert ChatProvider(vendor, stored=lambda name: name == "OPENROUTER_API_KEY").usable() is True
    assert ChatProvider(vendor, stored=lambda name: False).usable() is False


def test_the_brain_is_what_the_build_returns() -> None:
    provider = ChatProvider(registry.vendor_for("openrouter"), stored=lambda name: True,
                            build=lambda: "the brain")

    assert provider.brain() == "the brain"


def test_a_missing_key_is_a_clear_error() -> None:
    def boom():
        raise BrainError("OPENROUTER_API_KEY is not set")

    with pytest.raises(BrainError) as raised:
        ChatProvider(registry.vendor_for("openrouter"), stored=lambda name: False, build=boom).brain()

    assert "OPENROUTER_API_KEY is not set" in str(raised.value)


def test_the_anthropic_wire_builds_the_native_brain() -> None:
    provider = ChatProvider(registry.vendor_for("anthropic"), api_key="fake", build=lambda: "native")

    assert provider.brain() == "native"


def test_the_compatible_vendor_reads_its_endpoint_and_model_from_the_user() -> None:
    vendor = registry.vendor_for("compatible")
    provider = ChatProvider(vendor, api_key="fake", endpoint=CUSTOM)

    request = plan_with(provider)
    body = json.loads(request.content)

    assert str(request.url) == CUSTOM.base_url + "/chat/completions"
    assert body["model"] == CUSTOM.model


def test_an_explicit_model_wins_over_the_vendors_default() -> None:
    provider = ChatProvider(registry.vendor_for("gemini"), model="chosen-model", api_key="fake")

    assert provider.brain().model == "chosen-model"


def test_the_model_environment_variable_still_wins_over_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FREEFALL_MODEL", "from-the-environment")
    provider = ChatProvider(registry.vendor_for("gemini"), api_key="fake")

    assert provider.brain().model == "from-the-environment"


def test_pinning_a_model_keeps_the_collaborators() -> None:
    stored = lambda name: True

    provider = ChatProvider(registry.vendor_for("openrouter"), stored=stored, build=lambda: "the brain")
    pinned = provider.with_model("some-model")

    assert pinned.name == provider.name and pinned.usable() is True and pinned.brain() == "the brain"


def test_the_brain_table_is_built_from_the_same_file() -> None:
    assert set(PROVIDERS) == {vendor.name for vendor in VENDORS}
    assert PROVIDERS["openrouter"] == {"base_url": "https://openrouter.ai/api/v1",
                                      "model": "deepseek/deepseek-v4.1-flash-1214:nitro",
                                      "key_env": "OPENROUTER_API_KEY", "cloud": True, "silence": 6.0}
    assert PROVIDERS["local"]["cloud"] is False and PROVIDERS["local"]["key_env"] is None


@pytest.mark.parametrize("name", ["nobody", "ollama", "compatible"])
def test_from_env_refuses_what_it_cannot_build(name: str) -> None:
    with pytest.raises(BrainError):
        ChatBrain.from_env(name)


@pytest.mark.parametrize("account", ["local", "ollama", "lmstudio", "vllm"])
def test_local_model_lists_are_fresh_each_request_and_never_use_a_menu_fallback(
    tmp_path: Path, account: str,
) -> None:
    def respond(payload: object, status: int = 200) -> httpx.Client:
        return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(status, json=payload)))

    first = respond({"data": [{"id": "first-model"}]})
    second = respond({"data": [{"id": "second-model"}]})
    failed = respond({}, 500)
    sent: list[object] = []
    try:
        vendors.list_models(wiretypes.ModelsList(account), sent.append, client=first, folder=tmp_path)
        vendors.list_models(wiretypes.ModelsList(account), sent.append, client=second, folder=tmp_path)
        vendors.list_models(wiretypes.ModelsList(account), sent.append, client=failed, folder=tmp_path)
    finally:
        first.close()
        second.close()
        failed.close()

    assert sent == [
        wiretypes.Models(account, ("first-model",)),
        wiretypes.Models(account, ("second-model",)),
        wiretypes.Models(account, ()),
    ]


class RecordingLock:
    def __init__(self) -> None:
        self.is_held = False
        self.entries = 0

    def __enter__(self) -> None:
        self.is_held = True
        self.entries += 1

    def __exit__(self, *_args: object) -> None:
        self.is_held = False


class FakeConnection:
    def __init__(self) -> None:
        self.lock = RecordingLock()
        self.invalidated_while_locked: list[bool] = []

    def invalidate(self) -> None:
        self.invalidated_while_locked.append(self.lock.is_held)


def test_a_failed_key_store_never_invalidates_the_connection() -> None:
    fake = FakeConnection()
    service = SimpleNamespace(connection=fake)
    sent: list[object] = []
    send = settingslive.invalidate_after_key_store(sent.append, service)

    vendors.store_key(wiretypes.KeySet("groq", "new-key"), send,
                      lambda variable, value: False,
                      lambda: wiretypes.Accounts(False, False, False))

    assert len(sent) == 1
    assert fake.invalidated_while_locked == []
    assert fake.lock.entries == 0


def test_a_successful_key_reply_invalidates_the_connection_under_its_lock() -> None:
    fake = FakeConnection()
    service = SimpleNamespace(connection=fake)
    sent: list[object] = []
    send = settingslive.invalidate_after_key_store(sent.append, service)

    send(wiretypes.AccountsChanged(wiretypes.Accounts(False, False, False)))

    assert len(sent) == 1
    assert fake.invalidated_while_locked == [True]
