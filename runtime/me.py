from __future__ import annotations

import os
import re

import yaml

from . import environment, support
from .redaction import spoken_secrets
from .redaction.value_mask import LiteralMask, hide_literals

FILE_NAME = "me.yaml"
_CASE_INSENSITIVE_KEYS = {"email", "username"}
_PLACEHOLDER = re.compile(r"\{(me\.[A-Za-z0-9_]+|secret\.\d+)\}")
_SECRET_PLACEHOLDER = re.compile(r"\{secret\.([0-9]+)\}")

_PROFILE: dict[str, str] | None = None


class Missing(LookupError):
    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(name)


def path() -> str:
    """The file the user edits, or the one FREEFALL_ME points at (tests and the benchmark)."""
    chosen = environment.variable("ME")

    return os.path.expanduser(chosen) if chosen else support.user_file(FILE_NAME)


def _read() -> dict[str, str]:
    try:
        with open(path(), encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
    except (OSError, yaml.YAMLError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    return {str(key): str(value).strip() for key, value in loaded.items()
            if isinstance(key, str) and isinstance(value, (str, int, float)) and str(value).strip()}


def profile() -> dict[str, str]:
    """The user's own data, read once per process."""
    global _PROFILE
    if _PROFILE is None:
        _PROFILE = _read()
    return _PROFILE


def reload() -> None:
    """Read the file again: the user edited it, or a test points FREEFALL_ME somewhere else."""
    global _PROFILE
    _PROFILE = None


def keys() -> list[str]:
    """What is known about the user: names only, never values."""
    return list(profile())


def mask_secrets(text: str, lang: str) -> tuple[str, list[str]]:
    """Replace every credential said out loud with {secret.N} and return the values in order."""
    return spoken_secrets.mask_secrets(text, lang)


class Vault:
    def __init__(self, profile_data: dict[str, str] | None = None, secrets: list[str] | None = None) -> None:
        self.profile = dict(profile() if profile_data is None else profile_data)
        self.secrets = list(secrets or [])

    def remember(self, secrets: list[str]) -> None:
        """Add a decode's secrets, keeping the number a secret already said has."""
        for value in secrets:
            if value not in self.secrets:
                self.secrets.append(value)

    def names(self) -> list[str]:
        """What is known, names only: the profile keys and the secrets said in this utterance."""
        return [f"me.{key}" for key in self.profile] + [f"secret.{number + 1}" for number in range(len(self.secrets))]

    def fill(self, text: str) -> tuple[str, bool]:
        """Fill the placeholders this data answers; used_secret says a password was used."""
        used_secret = False

        def replace(match: re.Match) -> str:
            nonlocal used_secret
            name = match.group(1)
            if name.startswith("secret."):
                used_secret = True
                return self._secret(name)
            return self._profile(name)

        return _PLACEHOLDER.sub(replace, text), used_secret

    def hide(self, text: str) -> str:
        """Put the placeholders back, for anything about to leave the Mac. Longest values first."""
        masks = [
            LiteralMask(value, f"{{me.{key}}}", key in _CASE_INSENSITIVE_KEYS)
            for key, value in self.profile.items() if len(value) >= 4
        ]
        masks += [
            LiteralMask(value, f"{{secret.{number + 1}}}", False)
            for number, value in enumerate(self.secrets) if value
        ]

        if not masks:
            return text
        return hide_literals(text, masks, self._known_placeholders(text))

    def _known_placeholders(self, text: str) -> dict[int, int]:
        known = frozenset(self.names())
        return {match.start(): match.end() for match in _PLACEHOLDER.finditer(text)
                if match.group(1).lower() in known}

    def renumber(self, masked: str, local: list[str]) -> str:
        """Number a decode's placeholders the way this utterance numbers its secrets."""
        if not local:
            return masked

        position = {value: number + 1 for number, value in enumerate(self.secrets)}
        max_digits = len(str(len(local)))

        def replace(match: re.Match[str]) -> str:
            digits = match.group(1)
            if digits.startswith("0") or len(digits) > max_digits:
                return match.group(0)
            number = int(digits)
            if number > len(local):
                return match.group(0)
            mapped = position.get(local[number - 1])
            if mapped is None:
                return match.group(0)
            return f"{{secret.{mapped}}}"

        return _SECRET_PLACEHOLDER.sub(replace, masked)

    def _secret(self, name: str) -> str:
        digits = name.removeprefix("secret.")
        if digits.startswith("0") or not digits.isascii() or not digits.isdigit():
            raise Missing(name)
        if len(digits) > len(str(len(self.secrets))):
            raise Missing(name)
        number = int(digits)
        if number > len(self.secrets):
            raise Missing(name)
        return self.secrets[number - 1]

    def _profile(self, name: str) -> str:
        key = name.split(".", 1)[1].lower()
        if key in self.profile:
            return self.profile[key]
        raise Missing(name)
