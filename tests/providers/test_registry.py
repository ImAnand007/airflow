from __future__ import annotations

from subprocess import CompletedProcess

import pytest

from runtime.local_endpoint import is_trusted_local_endpoint
from runtime.providers import reading, registry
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


def test_only_the_llama_server_is_sent_a_grammar() -> None:
    assert [vendor.name for vendor in registry.vendors() if vendor.takes_grammar] == ["local"]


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


def test_every_registry_vendor_is_an_allowed_metrics_provider() -> None:
    from runtime.metrics import Event

    for vendor in registry.vendors():
        for name in (vendor.name, vendor.account):
            assert Event("model", name, "some-model").provider == name


def test_key_names_are_the_environment_variables_the_vendors_read() -> None:
    assert set(registry.key_names()) == {
        vendor.key_env for vendor in registry.vendors() if vendor.key_env is not None
    }
    assert "OPENROUTER_API_KEY" in registry.key_names() and "HF_TOKEN" in registry.key_names()


def test_a_claude_prefix_carries_the_options_that_family_rejects() -> None:
    for model in ("claude-opus-5-5", "anthropic/claude-sonnet-5.5"):
        quirk = registry.quirk_for(model)

        assert quirk is not None
        assert quirk.rejects_temperature and quirk.rejects_disabled_reasoning
        assert quirk.minimum_max_tokens == 4096


def test_a_haiku_claude_prefix_accepts_disabled_reasoning_and_keeps_the_rest() -> None:
    for model in ("claude-haiku-5-5", "anthropic/claude-haiku-5.5:nitro"):
        quirk = registry.quirk_for(model)

        assert quirk is not None
        assert quirk.rejects_temperature and quirk.rejects_disabled_reasoning is False
        assert quirk.minimum_max_tokens == 4096 and quirk.cache_system is True


def test_a_model_outside_every_family_has_no_quirk() -> None:
    assert registry.quirk_for("google/gemini-3.5-flash") is None


@pytest.mark.parametrize("model", [
    "openai/gpt-6.2", "openai/gpt-6.3-terra", "gpt-6.2", "gpt-6.3-flash",
    "google/gemini-3.6-flash", "gemini-3.6-pro",
])
def test_the_families_measured_today_refuse_disabled_reasoning(model: str) -> None:
    quirk = registry.quirk_for(model)

    assert quirk is not None and quirk.rejects_disabled_reasoning is True


def test_a_narrower_prefix_overrides_the_family_it_belongs_to() -> None:
    wider = registry.quirk_for("openai/gpt-6.1-terra")
    narrower = registry.quirk_for("openai/gpt-6.2-terra")

    assert wider is not None and wider.rejects_disabled_reasoning is False
    assert narrower is not None and narrower.rejects_disabled_reasoning is True


def test_a_narrower_prefix_keeps_the_rest_of_its_family_options() -> None:
    gpt = registry.quirk_for("openai/gpt-6.3-terra")
    gemini = registry.quirk_for("google/gemini-3.6-flash")

    assert gpt is not None and gpt.rejects_temperature is True
    assert gemini is not None and gemini.rejects_temperature is False


def test_a_claude_prefix_asks_for_a_cacheable_system_block() -> None:
    quirk = registry.quirk_for("anthropic/claude-sonnet-5")

    assert quirk is not None and quirk.cache_system is True


def test_a_family_that_does_not_cache_its_system_block_says_so() -> None:
    quirk = registry.quirk_for("google/gemini-3.6-flash")

    assert quirk is not None and quirk.cache_system is False and quirk.caches_unasked is False


def test_every_key_name_can_be_stored_and_read_through_airflows_entry() -> None:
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


GOOD_ENTRY = {"base_url": "https://api.example/v1", "key_env": "EXAMPLE_API_KEY", "cloud": True,
              "default_model": "", "wire": "chat", "models_path": "/models", "vision": "unknown"}
GOOD_QUIRK = {"prefixes": ["example-"], "rejects_temperature": True,
              "rejects_disabled_reasoning": False, "minimum_max_tokens": 0}


def providers_table(entry: dict[str, object] | None = None, quirks: object = None) -> dict[str, object]:
    return {"providers": {"example": GOOD_ENTRY | (entry or {})}, "quirks": quirks or {"example": GOOD_QUIRK}}


def test_a_complete_vendor_table_parses() -> None:
    vendors, quirks = reading.parse(providers_table())

    assert vendors[0].name == "example" and vendors[0].account == "example"
    assert quirks[0].prefix == "example-"


def test_a_quirk_without_the_cache_field_does_not_cache_by_default() -> None:
    _, quirks = reading.parse(providers_table())

    assert quirks[0].cache_system is False


def test_a_quirk_says_when_it_wants_a_cacheable_system_block() -> None:
    _, quirks = reading.parse(providers_table(quirks={"example": GOOD_QUIRK | {"cache_system": True}}))

    assert quirks[0].cache_system is True


def test_a_quirk_says_when_its_vendor_caches_without_being_asked() -> None:
    _, plain = reading.parse(providers_table())
    _, unasked = reading.parse(providers_table(quirks={"example": GOOD_QUIRK | {"caches_unasked": True}}))

    assert plain[0].caches_unasked is False and unasked[0].caches_unasked is True


@pytest.mark.parametrize("payload", [None, [], {"providers": {}}, {"providers": {}, "quirks": {}},
                                     {"providers": {"x": GOOD_ENTRY}}])
def test_a_table_that_is_not_exactly_the_two_known_tables_is_refused(payload: object) -> None:
    with pytest.raises(ValueError):
        reading.parse(payload)


@pytest.mark.parametrize(("field", "value"), [
    ("cloud", "true"), ("cloud", 1), ("key_env", "bad name"), ("key_env", None),
    ("base_url", "api.example/v1"), ("base_url", "https://api.example/v1/"),
    ("default_model", "bad model"), ("wire", "grpc"), ("models_path", "models"),
    ("vision", "maybe"), ("unknown_field", 1), ("account", "Bad Name"),
])
def test_a_vendor_field_outside_the_contract_is_refused(field: str, value: object) -> None:
    with pytest.raises(ValueError):
        reading.parse(providers_table({field: value}))


def test_two_vendors_cannot_share_an_account_or_a_key() -> None:
    same_account = {"providers": {"example": GOOD_ENTRY, "other": GOOD_ENTRY | {"account": "example"}},
                    "quirks": {}}
    same_key = {"providers": {"example": GOOD_ENTRY, "other": GOOD_ENTRY}, "quirks": {}}

    with pytest.raises(ValueError):
        reading.parse(same_account)
    with pytest.raises(ValueError):
        reading.parse(same_key)


@pytest.mark.parametrize("quirks", [
    {"example": GOOD_QUIRK | {"extra": 1}}, {"example": GOOD_QUIRK | {"prefixes": []}},
    {"example": GOOD_QUIRK | {"minimum_max_tokens": -1}}, "quirks",
    {"first": GOOD_QUIRK, "second": GOOD_QUIRK},
])
def test_a_quirk_outside_the_contract_is_refused(quirks: object) -> None:
    with pytest.raises(ValueError):
        reading.parse(providers_table(quirks=quirks))


def test_a_local_vendor_must_name_a_base_url_and_no_key() -> None:
    with pytest.raises(ValueError):
        reading.parse(providers_table({"cloud": False, "key_env": None, "base_url": ""}))

    vendors, _ = reading.parse(providers_table({"cloud": False, "key_env": None,
                                               "base_url": "http://127.0.0.1:1/v1"}))

    assert vendors[0].is_local and vendors[0].key_env is None
