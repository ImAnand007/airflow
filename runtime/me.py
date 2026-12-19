from __future__ import annotations

import os
import re

import yaml

from . import environment, support
from . import lang as L

FILE_NAME = "me.yaml"
_CASE_INSENSITIVE_KEYS = {"email", "username"}
_TRAILING = ".,;:!?"
_TOKEN = re.compile(r'"[^"]*"|\'[^\']*\'|\S+')
_PLACEHOLDER = re.compile(r"\{(me\.[A-Za-z0-9_]+|secret\.\d+)\}")
_SECRET_PLACEHOLDER = re.compile(r"\{secret\.(\d+)\}")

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
    """Replace every password said out loud with {secret.N} and return the values in the order they
    were said. Only what follows a word of the pack's `secret_words` counts as said out loud."""
    words = _words(lang)
    if not text or not words:
        return text, []
    tokens = list(_TOKEN.finditer(text))
    pieces: list[str] = []
    secrets: list[str] = []
    last, index = 0, 0
    while index < len(tokens):
        found = _value_at(tokens, index, words, lang)
        if found is None:
            index += 1
            continue
        value, start, end, index = found
        pieces.append(text[last:start])
        pieces.append(f"{{secret.{_number(secrets, value)}}}")
        last = end
    if not secrets:
        return text, []
    pieces.append(text[last:])
    return "".join(pieces), secrets


def _words(lang: str) -> set[str]:
    return {L.fold(str(word)) for word in (L.load(lang).fast or {}).get("secret_words") or []}


def _joiners(lang: str) -> set[str]:
    """The words that may sit between a secret word and its value (a lone colon is skipped too)."""
    fast = L.load(lang).fast or {}
    listed = list(fast.get("articles") or []) + list(fast.get("secret_particles") or [])
    return {L.fold(str(word)) for word in listed}


def _is_quoted(token: str) -> bool:
    return len(token) >= 2 and token[0] in "\"'" and token[-1] == token[0]


def _secret_word(token: str, words: set[str]) -> bool:
    head = token.split(":", 1)[0].split("=", 1)[0].rstrip(_TRAILING)
    return L.fold(head) in words


def _value_at(tokens: list, index: int, words: set[str], lang: str):
    """The secret this token says, with the span to replace, or None when it says none."""
    token = tokens[index].group()
    if _is_quoted(token):
        return None
    for separator in (":", "="):
        head, found, tail = token.partition(separator)
        if not found or L.fold(head.rstrip(_TRAILING)) not in words:
            continue
        value = tail.rstrip(_TRAILING)
        if value:
            start = tokens[index].start() + len(head) + 1
            return value, start, start + len(value), index + 1
    if not _secret_word(token, words):
        return None
    return _value_after(tokens, index + 1, lang)


def _value_after(tokens: list, start: int, lang: str):
    joiners = _joiners(lang)
    index = start
    while index < len(tokens):
        token = tokens[index].group()
        if _is_quoted(token):
            if token[1:-1]:
                return token[1:-1], tokens[index].start(), tokens[index].end(), index + 1
            index += 1
            continue
        stripped = token.rstrip(_TRAILING)
        if stripped and L.fold(stripped) not in joiners:
            end = tokens[index].start() + len(stripped)
            return stripped, tokens[index].start(), end, index + 1
        index += 1
    return None


def _number(secrets: list[str], value: str) -> int:
    if value not in secrets:
        secrets.append(value)
    return secrets.index(value) + 1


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
        pairs = [(value, f"{{me.{key}}}", key in _CASE_INSENSITIVE_KEYS)
                 for key, value in self.profile.items() if len(value) >= 4]
        pairs += [(value, f"{{secret.{number + 1}}}", False) for number, value in enumerate(self.secrets) if value]
        pairs.sort(key=lambda pair: len(pair[0]), reverse=True)
        for value, placeholder, ignore_case in pairs:
            text = re.sub(re.escape(value), placeholder, text, flags=re.IGNORECASE if ignore_case else 0)
        return text

    def renumber(self, masked: str, local: list[str]) -> str:
        """Number a decode's placeholders the way this utterance numbers its secrets."""
        if not local:
            return masked
        position = {value: number + 1 for number, value in enumerate(self.secrets)}
        return _SECRET_PLACEHOLDER.sub(lambda m: f"{{secret.{position[local[int(m.group(1)) - 1]]}}}", masked)

    def _secret(self, name: str) -> str:
        number = int(name.split(".", 1)[1])
        if 1 <= number <= len(self.secrets):
            return self.secrets[number - 1]
        raise Missing(name)

    def _profile(self, name: str) -> str:
        key = name.split(".", 1)[1].lower()
        if key in self.profile:
            return self.profile[key]
        raise Missing(name)
