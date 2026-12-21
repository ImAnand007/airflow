from __future__ import annotations

from dataclasses import dataclass

from .. import privacy
from . import clean
from .enums import ScopeKind
from .guard import refuse_sensitive
from .limits import MAX_APP_CHARACTERS, MAX_KEY_CHARACTERS, MAX_VALUE_CHARACTERS


@dataclass(frozen=True)
class Scope:
    """Where a fact applies: one app or the user's global memory."""

    kind: ScopeKind
    app: str = ""

    def __post_init__(self) -> None:
        if self.kind is ScopeKind.GLOBAL:
            if not isinstance(self.app, str) or self.app:
                raise ValueError("a global scope has no app")
            return
        if self.kind is not ScopeKind.APP:
            raise ValueError("a scope kind must be app or global")
        if not isinstance(self.app, str):
            raise ValueError("an app scope is a bundle id such as com.example.app")
        if len(self.app) > MAX_APP_CHARACTERS:
            raise ValueError(f"an app scope holds at most {MAX_APP_CHARACTERS} characters")
        try:
            normalized = privacy.normalize("app", self.app)
        except ValueError as error:
            raise ValueError("an app scope is a bundle id such as com.example.app") from error
        if normalized != self.app:
            raise ValueError("an app scope must be a normalized bundle id")


@dataclass(frozen=True)
class Fact:
    scope: Scope
    key: str
    value: str


_GLOBAL = Scope(ScopeKind.GLOBAL)


def global_scope() -> Scope:
    """The scope shared by every app."""
    return _GLOBAL


def app_scope(app: str) -> Scope:
    """The scope of one app bundle id, normalized and validated."""
    if not isinstance(app, str):
        raise ValueError("an app scope is a bundle id such as com.example.app")
    return Scope(ScopeKind.APP, privacy.normalize("app", app))


def fact_for(scope: Scope, key: str, value: str) -> Fact:
    """The cleaned, validated fact for the scope, or ValueError for unsafe or oversized fields."""
    if not isinstance(scope, Scope):
        raise ValueError("a fact needs an explicit scope")
    if not isinstance(key, str) or not isinstance(value, str):
        raise ValueError("a fact key and value are text")
    if len(key) > MAX_KEY_CHARACTERS:
        raise ValueError(f"a key holds at most {MAX_KEY_CHARACTERS} characters")
    if len(value) > MAX_VALUE_CHARACTERS:
        raise ValueError(f"a value holds at most {MAX_VALUE_CHARACTERS} characters")
    key_line = clean.field_line(key)
    value_line = clean.field_line(value)
    normalized = clean.normalize_key(key_line)
    if not normalized:
        raise ValueError("a fact needs a key")
    if len(normalized) > MAX_KEY_CHARACTERS:
        raise ValueError(f"a key holds at most {MAX_KEY_CHARACTERS} characters")
    if not value_line:
        raise ValueError("a fact needs a value")
    refuse_sensitive("fact", f"{key_line} {value_line}")
    return Fact(scope=scope, key=normalized, value=value_line)
