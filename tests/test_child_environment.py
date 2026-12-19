from __future__ import annotations

from collections.abc import Sequence
from typing import NoReturn

import pytest

from runtime.providers.child_environment import planner_environment
from runtime.providers.process import Subprocess

SESSION_VARIABLES = ("HOME", "PATH", "USER", "TMPDIR")
LOCALE_VARIABLES = (
    "LANG", "LANGUAGE", "LC_ALL", "LC_COLLATE", "LC_CTYPE", "LC_IDENTIFICATION",
    "LC_MEASUREMENT", "LC_MESSAGES", "LC_MONETARY", "LC_NAME", "LC_NUMERIC",
    "LC_PAPER", "LC_TELEPHONE", "LC_TIME", "__CF_USER_TEXT_ENCODING",
)
PROXY_VARIABLES = (
    "ALL_PROXY", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY",
    "all_proxy", "http_proxy", "https_proxy", "no_proxy",
)
CERTIFICATE_VARIABLES = (
    "CURL_CA_BUNDLE", "CURL_CA_PATH", "NODE_EXTRA_CA_CERTS",
    "REQUESTS_CA_BUNDLE", "SSL_CERT_DIR", "SSL_CERT_FILE",
)
CONFIGURATION_VARIABLES = ("CLAUDE_CONFIG_DIR", "CODEX_HOME")
PROVIDER_SECRETS = (
    "OPENROUTER_API_KEY", "GEMINI_API_KEY", "AI_GATEWAY_API_KEY",
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "ANTHROPIC_BEDROCK_BASE_URL", "ANTHROPIC_VERTEX_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN",
    "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID",
    "CODEX_API_KEY", "CODEX_BASE_URL", "AZURE_OPENAI_API_KEY",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
)


class StopBeforePipes(Exception):
    pass


class CapturingSpawn:
    def __init__(self) -> None:
        self.options: dict[str, object] = {}

    def __call__(self, argv: Sequence[str], **options: object) -> NoReturn:
        self.options = options
        raise StopBeforePipes()


@pytest.mark.parametrize("name", SESSION_VARIABLES)
def test_signed_in_session_variables_are_preserved(name: str) -> None:
    assert planner_environment({name: "/Users/example"}) == {name: "/Users/example"}


@pytest.mark.parametrize("name", LOCALE_VARIABLES)
def test_system_locale_variables_are_preserved(name: str) -> None:
    assert planner_environment({name: "es_AR.UTF-8"}) == {name: "es_AR.UTF-8"}


@pytest.mark.parametrize("name", PROXY_VARIABLES)
def test_system_proxy_variables_are_preserved(name: str) -> None:
    assert planner_environment({name: "http://proxy.example:8080"}) == {name: "http://proxy.example:8080"}


@pytest.mark.parametrize("name", CERTIFICATE_VARIABLES)
def test_system_certificate_paths_are_preserved(name: str) -> None:
    assert planner_environment({name: "/etc/ssl/certs"}) == {name: "/etc/ssl/certs"}


@pytest.mark.parametrize("name", CONFIGURATION_VARIABLES)
def test_cli_configuration_directories_are_preserved(name: str) -> None:
    assert planner_environment({name: "/Users/example/.planner"}) == {name: "/Users/example/.planner"}


@pytest.mark.parametrize("name", PROVIDER_SECRETS)
def test_subscription_provider_keys_tokens_and_endpoints_are_removed(name: str) -> None:
    assert planner_environment({name: "fake-secret"}) == {}


def test_unknown_variables_and_freefall_controls_are_not_passed_to_the_planner() -> None:
    inherited = {"UNRELATED": "value", "FREEFALL_CLOUD": "1", "CHE_BRAIN": "openrouter"}

    assert planner_environment(inherited) == {}


def test_a_mixed_environment_keeps_only_allowlisted_variables() -> None:
    inherited = {
        "HOME": "/Users/example",
        "PATH": "/usr/local/bin:/usr/bin",
        "HTTPS_PROXY": "http://proxy.example:8080",
        "SSL_CERT_FILE": "/etc/ssl/cert.pem",
        "CLAUDE_CONFIG_DIR": "/Users/example/.claude",
        "CODEX_HOME": "/Users/example/.codex",
        "ANTHROPIC_API_KEY": "fake-key",
        "OPENAI_BASE_URL": "https://billing.example",
    }
    expected = {
        "HOME": "/Users/example",
        "PATH": "/usr/local/bin:/usr/bin",
        "HTTPS_PROXY": "http://proxy.example:8080",
        "SSL_CERT_FILE": "/etc/ssl/cert.pem",
        "CLAUDE_CONFIG_DIR": "/Users/example/.claude",
        "CODEX_HOME": "/Users/example/.codex",
    }

    assert planner_environment(inherited) == expected


def test_missing_variable_values_are_not_invented() -> None:
    assert planner_environment({}) == {}


def test_building_the_environment_does_not_share_the_inherited_mapping() -> None:
    inherited = {"HOME": "/Users/example", "OPENAI_API_KEY": "fake-key"}

    result = planner_environment(inherited)
    result["PATH"] = "/injected"

    assert inherited == {"HOME": "/Users/example", "OPENAI_API_KEY": "fake-key"}


def test_subprocess_preserves_an_explicitly_injected_environment() -> None:
    spawn = CapturingSpawn()
    explicit = {"PLANNER_TEST_VALUE": "kept", "FREEFALL_TEST_FLAG": "1"}

    with pytest.raises(StopBeforePipes):
        Subprocess(["planner", "--json"], ".", explicit, 1.0, spawn=spawn)

    assert spawn.options["env"] is explicit
