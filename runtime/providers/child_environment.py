from __future__ import annotations

from collections.abc import Mapping

SESSION_VARIABLES = ("HOME", "PATH", "USER", "TMPDIR")
LOCALE_VARIABLES = (
    "LANG",
    "LANGUAGE",
    "LC_ADDRESS",
    "LC_ALL",
    "LC_COLLATE",
    "LC_CTYPE",
    "LC_IDENTIFICATION",
    "LC_MEASUREMENT",
    "LC_MESSAGES",
    "LC_MONETARY",
    "LC_NAME",
    "LC_NUMERIC",
    "LC_PAPER",
    "LC_TELEPHONE",
    "LC_TIME",
    "__CF_USER_TEXT_ENCODING",
)
PROXY_VARIABLES = (
    "ALL_PROXY",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "all_proxy",
    "http_proxy",
    "https_proxy",
    "no_proxy",
)
CERTIFICATE_VARIABLES = (
    "CURL_CA_BUNDLE",
    "CURL_CA_PATH",
    "NODE_EXTRA_CA_CERTS",
    "REQUESTS_CA_BUNDLE",
    "SSL_CERT_DIR",
    "SSL_CERT_FILE",
)
PLANNER_CONFIGURATION_VARIABLES = ("CLAUDE_CONFIG_DIR", "CODEX_HOME")
ALLOWED_VARIABLES = (
    *SESSION_VARIABLES,
    *LOCALE_VARIABLES,
    *PROXY_VARIABLES,
    *CERTIFICATE_VARIABLES,
    *PLANNER_CONFIGURATION_VARIABLES,
)


def planner_environment(inherited: Mapping[str, str]) -> dict[str, str]:
    """The environment for a planner CLI, keeping only allowlisted variables.

    Args:
        inherited: Variables of the process that starts the planner.

    Returns:
        A new mapping with only the allowlisted variables present in inherited.
    """
    return {name: inherited[name] for name in ALLOWED_VARIABLES if name in inherited}
