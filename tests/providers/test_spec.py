from __future__ import annotations

import pytest

from runtime.providers import spec


def test_a_vendor_name_and_a_vendor_model_round_trip() -> None:
    for text in ("groq", "groq:some-model", "ollama:qwen3", "openrouter:anthropic/claude-sonnet-5.5",
                 "openrouter:deepseek/deepseek-v4.1-flash-1214:nitro", "vllm:meta-llama/Llama-4-70B"):
        assert spec.render(spec.parse(text)) == text


def test_the_model_keeps_its_own_case_and_the_vendor_does_not() -> None:
    parsed = spec.parse("  Groq:Mixed-Case_Model.v2  ")

    assert (parsed.vendor, parsed.model) == ("groq", "Mixed-Case_Model.v2")


def test_a_name_without_a_model_has_no_model() -> None:
    assert spec.parse("key").model is None
    assert spec.parse("key").vendor == "key"


@pytest.mark.parametrize("text", [
    "", "   ", "-groq", "gro q", "groq:", "groq:bad model", "groq:model;rm", "nobody!",
    "a" * (spec.MAXIMUM_LENGTH + 1), "groq/" + "model",
])
def test_anything_that_is_not_a_vendor_with_an_optional_model_is_refused(text: str) -> None:
    with pytest.raises(ValueError):
        spec.parse(text)


def test_a_non_text_account_is_refused() -> None:
    with pytest.raises(ValueError):
        spec.parse(7)
