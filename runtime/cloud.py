"""Whether a request the Mac cannot resolve by itself may go to a cloud planner, and which account.

Nothing leaves the Mac by accident, and nothing has to be set up in a terminal either. In order:

1. `FREEFALL_CLOUD` in the environment decides when it is set: 1/true/yes/on/auto, or 0/false/no/off.
2. Otherwise the user's choice, kept in the settings file (the menu's "Automatic" or "Only on
   this Mac"): `"cloud": true` or `false`.
3. Otherwise, when the user never chose: yes if they named an account (the `account` setting or
   `FREEFALL_PLANNER`, "claude" for example). The Mac app requires that choice. The CLI also accepts
   a key for it in Freefall's own keychain entry (`python -m runtime.secrets OPENROUTER_API_KEY`), which
   is something done on purpose, for this. A key that is merely present in a shell's environment is
   not consent.

Which planner the request goes to is the `account` setting (runtime/providers): "auto" (the first
available of a stored key, claude, chatgpt), any vendor of data/providers.yaml ("key", "gemini",
"groq", "ollama", ...), a vendor with its model ("groq:some-model"), "claude", "chatgpt" or "none".
The old `planner` setting and `FREEFALL_PLANNER` still work as aliases (openrouter is key, codex is
chatgpt).
"""
from __future__ import annotations

import json
import os

from . import environment, wiretypes
from .providers import registry

ON = ("1", "true", "yes", "on", "auto")
OFF = ("0", "false", "no", "off")
KEY = "OPENROUTER_API_KEY"
ACCOUNTS = ("auto", *registry.accounts(), *wiretypes.PROGRAM_ACCOUNTS, "none")
ALIASES = {"openrouter": "key", "codex": "chatgpt"}


def _settings_path() -> str:
    from .activation import settings_path
    return settings_path()


def _account(value: str) -> str:
    normalized = value.strip()
    if ":" in normalized:
        return normalized

    lowered = normalized.lower()

    return ALIASES.get(lowered, lowered)


def is_known_account(account: str) -> bool:
    """Whether the account is one the user may choose or a vendor with a model spec."""
    if account in ("auto", "none", *wiretypes.PROGRAM_ACCOUNTS):
        return True
    try:
        registry.choice(account)
    except ValueError:
        return False

    return True


def chosen(path: str | None = None) -> bool | None:
    """What the settings file says: True, False, or None when the user never chose."""
    try:
        with open(path or _settings_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    value = data.get("cloud") if isinstance(data, dict) else None
    return value if isinstance(value, bool) else None


def allowed(environ=None, path: str | None = None, key_stored=None) -> bool:
    env = os.environ if environ is None else environ
    said = (environment.variable("CLOUD", env) or "").strip().lower()
    if said in ON:
        return True
    if said in OFF:
        return False
    choice = chosen(path)
    if choice is not None:
        return choice
    account = planner_name(env, path)
    if not is_known_account(account) or account == "none":
        return False
    if account != "auto":
        # Naming an account (in the settings or FREEFALL_PLANNER) is choosing a planner, which is what
        # consent is here. "auto" is not a choice: it still needs a stored key, as before.
        return True
    if environment.variable("REQUIRE_ACCOUNT_CHOICE", env) == "1":
        return False
    if key_stored is None:
        from . import secrets
        key_stored = lambda: secrets.stored(KEY)      # noqa: E731
    try:
        return bool(key_stored())
    except Exception:  # noqa: BLE001  not knowing is a no
        return False


def choose(value: bool, path: str | None = None) -> None:
    """Keep the user's choice, leaving everything else in the settings file as it is."""
    target = path or _settings_path()
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data["cloud"] = bool(value)
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, target)


def choose_account(account: str, path: str | None = None, *, enabled: bool | None = None) -> None:
    """Keep which account the user chose ("auto", any vendor, "claude", "chatgpt" or "none"),
    leaving everything else in the settings file as it is. A value that is none of those is
    refused."""
    if not is_known_account(account):
        raise ValueError(f"unknown account {account!r}; one of {', '.join(ACCOUNTS)}")
    target = path or _settings_path()
    try:
        with open(target, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    data["account"] = account
    if enabled is not None:
        data["cloud"] = enabled and account != "none"
    data.pop("planner", None)                      # the older name for the same choice
    os.makedirs(os.path.dirname(os.path.abspath(target)), exist_ok=True)
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
    os.replace(tmp, target)


def planner_name(environ=None, path: str | None = None) -> str:
    """Which account the user chose for what the Mac cannot resolve: "auto" (the default), a vendor
    of data/providers.yaml, "key", "claude", "chatgpt" or "none". `FREEFALL_PLANNER`, else `account`
    in the settings, else the older `planner` key; the old names are read as aliases (openrouter is
    key, codex is chatgpt)."""
    env = os.environ if environ is None else environ
    said = (environment.variable("PLANNER", env) or "").strip()
    if said:
        return _account(said)
    try:
        with open(path or _settings_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return "auto"
    value = (data.get("account") or data.get("planner")) if isinstance(data, dict) else None

    return _account(value) if isinstance(value, str) and value.strip() else "auto"


def reported_account() -> str:
    """The chosen account as a client may be told it: an account this build does not know is "none",
    since no request can go to it and a client refuses the whole record that carries it."""
    account = planner_name()

    return account if is_known_account(account) else "none"


def planner(environ=None, path: str | None = None):
    """The brain for the account the user chose, built. Raises BrainError when it cannot be: an
    unknown account, no stored key, or the program is not installed. Never picks another account
    than the chosen one: a request is not sent somewhere the user did not choose."""
    from .planner import BrainError
    from .providers import choose
    account = planner_name(environ, path)
    provider = choose(account)
    if provider is None:
        raise BrainError(f"no planner for account {account!r}; known: {', '.join(ACCOUNTS)}")

    return provider.brain()
