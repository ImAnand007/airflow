from __future__ import annotations

import re
from functools import cache

from .. import lang, privacy
from ..redaction.secret_tokens import has_placeholder
from ..redaction.spoken_secrets import mask_secrets

_URL_USERINFO = re.compile(r"(?:[a-z][a-z0-9+.-]*:)?//[^/\s?#]*@", re.IGNORECASE)


def refuse_sensitive(label: str, text: str) -> None:
    """Raise ValueError when the text holds sensitive content, a credential, a userinfo URL or a placeholder."""
    if (
        has_placeholder(text)
        or privacy.is_sensitive_text(text)
        or _URL_USERINFO.search(text) is not None
        or _announces_credential(text)
    ):
        raise ValueError(f"{label} looks like a secret or credential")


@cache
def _language_codes() -> tuple[str, ...]:
    return tuple(lang.available())


def _announces_credential(text: str) -> bool:
    return any(mask_secrets(text, code)[0] != text for code in _language_codes())
