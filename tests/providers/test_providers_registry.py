from __future__ import annotations

import pytest

from runtime.planner import BrainError
from runtime.providers import AUTO_ORDER, choose, providers, usable
from runtime.providers import registry as provider_directory
from runtime.providers.catalogue import settings_for

from tests.support.providers_fakes import FakeRunner, FakeProcess, StubProvider, installed_only


def fake_providers():
    registry = {
        "key": StubProvider("key", is_usable=False),
        "claude": StubProvider("claude", is_usable=False),
        "chatgpt": StubProvider("chatgpt", is_usable=False),
    }
    return registry


def test_the_registry_has_every_vendor_and_the_two_subscriptions():
    registry = providers(which=installed_only(), runner=FakeRunner(FakeProcess()))
    vendors = {vendor.account for vendor in provider_directory.vendors()}

    assert set(registry) == vendors | {"claude", "chatgpt"}
    assert {"key", "gemini", "vercel", "openai", "anthropic", "groq", "ollama"} <= set(registry)
    assert registry["claude"].name == "claude"
    assert registry["chatgpt"].name == "chatgpt"
    assert registry["key"].name == "key"


def test_usable_reports_each_provider():
    registry = fake_providers()
    registry["claude"] = StubProvider("claude", is_usable=True)

    assert usable(registry) == {"key": False, "claude": True, "chatgpt": False}


def test_auto_takes_the_first_usable_in_the_measured_order():
    registry = fake_providers()
    registry["chatgpt"] = StubProvider("chatgpt", is_usable=True)

    assert choose("auto", registry).name == "chatgpt"


def test_auto_prefers_the_key_over_the_subscriptions():
    registry = fake_providers()
    registry["key"] = StubProvider("key", is_usable=True)
    registry["claude"] = StubProvider("claude", is_usable=True)

    assert choose("auto", registry).name == "key"


def test_auto_gives_nothing_when_no_provider_is_usable():
    assert choose("auto", fake_providers()) is None


def test_auto_order_is_the_measured_speed_order():
    assert AUTO_ORDER == ("key", "claude", "chatgpt")


@pytest.mark.parametrize("usable_names", [
    (),
    ("key",),
    ("claude",),
    ("chatgpt",),
    ("key", "claude"),
    ("key", "chatgpt"),
    ("claude", "chatgpt"),
    ("key", "claude", "chatgpt"),
])
def test_auto_picks_the_first_usable_of_every_combination(usable_names):
    registry = {name: StubProvider(name, is_usable=name in usable_names)
                for name in ("key", "claude", "chatgpt")}
    expected = next((name for name in AUTO_ORDER if name in usable_names), None)

    provider = choose("auto", registry)

    assert (provider.name if provider is not None else None) == expected


def test_a_named_account_returns_that_provider_even_when_it_cannot_be_used():
    registry = fake_providers()

    assert choose("claude", registry).name == "claude"
    assert choose("key", registry).name == "key"


def test_none_and_an_unknown_account_give_nothing():
    registry = fake_providers()

    assert choose("none", registry) is None
    assert choose("nobody", registry) is None


def test_a_vendor_model_spec_selects_that_provider_and_model():
    from runtime.providers.generic import ChatProvider

    vendor = provider_directory.vendor_for("groq")
    registry = {"groq": ChatProvider(vendor, api_key="fake")}

    chosen = choose("groq:some-model", registry)

    assert chosen.name == "groq" and chosen.brain().model == "some-model"
    assert choose("groq", registry) is registry["groq"]


def test_a_spec_for_an_unknown_vendor_or_an_unparsable_name_gives_nothing():
    assert choose("nobody:some-model", fake_providers()) is None
    assert choose("nobody!", fake_providers()) is None


def test_a_provider_that_cannot_select_a_model_refuses_the_spec():
    with pytest.raises(BrainError):
        choose("claude:some-model", fake_providers())


def test_the_catalogue_pins_the_measured_model_for_each_program():
    assert settings_for("claude").model == "sonnet" and settings_for("claude").effort == "low"
    assert settings_for("chatgpt").model == "gpt-reserve" and settings_for("chatgpt").effort == "low"


def test_an_unpinned_program_is_refused():
    with pytest.raises(BrainError):
        settings_for("nobody")
