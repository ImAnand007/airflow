from __future__ import annotations

from subprocess import CompletedProcess

import pytest

from runtime.local_endpoint import is_trusted_local_endpoint
from runtime.providers import registry
from runtime.providers.spec import parse


def test_the_data_file_lists_every_vendor_this_phase_asks_for() -> None:
    names = {vendor.name for vendor in registry.vendors()}

    assert {"openrouter", "gemini", "vercel", "openai", "anthropic", "deepseek", "groq", "xai",
            "mistral", "together", "fireworks", "cerebras", "nvidia", "huggingface", "local",
            "ollama", "lmstudio", "vllm", "compatible"} <= names


def test_openrouter_is_the_existing_key_account() -> None:
    vendor = registry.vendor_for("key")

    assert vendor.name == "openrouter" and vendor.account == "key"
    assert vendor.base_url == "https://openrouter.ai/api/v1"
    assert vendor.key_env == "OPENROUTER_API_KEY"
    assert vendor.default_model == "deepseek/deepseek-v4.1-flash-1214:nitro"


def test_local_vendors_are_loopback_servers_without_a_key() -> None:
    local = [vendor for vendor in registry.vendors() if vendor.is_local]

    assert {vendor.name for vendor in local} == {"local", "ollama", "lmstudio", "vllm"}
    for vendor in local:
        assert vendor.key_env is None
        assert is_trusted_local_endpoint(vendor.base_url)


def test_a_cloud_vendor_always_names_a_distinct_key() -> None:
    keys = [vendor.key_env for vendor in registry.vendors() if vendor.cloud]

    assert all(keys) and len(set(keys)) == len(keys)


def test_every_default_model_is_a_known_id_or_left_to_the_user() -> None:
    from runtime.intelligence.catalog import is_valid_model_id

    for vendor in registry.vendors():
        assert vendor.default_model == "" or is_valid_model_id(vendor.default_model)


def test_only_the_custom_vendor_reads_its_endpoint_from_the_settings() -> None:
    assert [vendor.name for vendor in registry.vendors() if vendor.reads_endpoint_from_settings] == [
        "compatible"
    ]


def test_the_anthropic_vendor_uses_the_native_wire_and_a_current_model() -> None:
    vendor = registry.vendor_for("anthropic")

    assert (vendor.wire, vendor.default_model) == ("anthropic", "claude-opus-5-5")


def test_a_choice_reads_a_vendor_or_an_account_with_an_optional_model() -> None:
    assert registry.choice("key").vendor.name == "openrouter"
    assert registry.choice("openrouter").vendor.name == "openrouter"
    chosen = registry.choice("groq:some-model")

    assert (chosen.vendor.account, chosen.model) == ("groq", "some-model")
    assert parse("groq:some-model").model == chosen.model


def test_an_unknown_vendor_is_refused() -> None:
    with pytest.raises(ValueError):
        registry.choice("nobody")


def test_key_names_are_the_environment_variables_the_vendors_read() -> None:
    assert set(registry.key_names()) == {
        vendor.key_env for vendor in registry.vendors() if vendor.key_env is not None
    }
    assert "OPENROUTER_API_KEY" in registry.key_names() and "HF_TOKEN" in registry.key_names()


def test_a_claude_prefix_carries_the_options_that_family_rejects() -> None:
    for model in ("claude-opus-5-5", "anthropic/claude-sonnet-5.5", "anthropic/claude-haiku-5.5:nitro"):
        quirk = registry.quirk_for(model)

        assert quirk is not None
        assert quirk.rejects_temperature and quirk.rejects_disabled_reasoning
        assert quirk.minimum_max_tokens == 4096


def test_a_model_outside_every_family_has_no_quirk() -> None:
    assert registry.quirk_for("google/gemini-3.5-flash") is None


def test_every_key_name_can_be_stored_and_read_through_freefalls_entry() -> None:
    from runtime import secrets

    entries: dict[str, str] = {}

    def run(argv: list[str], **_: object) -> CompletedProcess[str]:
        account = argv[argv.index("-a") + 1]
        if argv[1] == "add-generic-password":
            entries[account] = argv[-1]
            return CompletedProcess(argv, 0, "", "")

        value = entries.get(account)

        return CompletedProcess(argv, 0 if value else 44, (value or "") + "\n", "")

    for name in registry.key_names():
        assert secrets.store(name, "fake-key", run=run) is True
        assert secrets.stored(name, run=run) is True
        assert secrets.get(name, run=run, environ={}) == "fake-key"


def test_the_key_command_refuses_a_name_no_vendor_reads(capsys: pytest.CaptureFixture[str]) -> None:
    from runtime import secrets

    assert secrets.main(["NOBODY_API_KEY"]) == 2
    assert "unknown key name" in capsys.readouterr().err
