from __future__ import annotations

from . import spec
from .reading import read
from .schema import Choice, Quirk, Vendor


def vendors() -> tuple[Vendor, ...]:
    """Every vendor of data/providers.yaml, in file order."""
    return read()[0]


def quirks() -> tuple[Quirk, ...]:
    """The request-option rules of data/providers.yaml, in file order."""
    return read()[1]


def accounts() -> tuple[str, ...]:
    """The account name of every vendor, in file order."""
    return tuple(vendor.account for vendor in vendors())


def key_names() -> tuple[str, ...]:
    """Every key name the vendors read from the environment or Freefall's own storage."""
    return tuple(vendor.key_env for vendor in vendors() if vendor.key_env is not None)


def vendor_for(name: str) -> Vendor | None:
    """The vendor named by its vendor name or by its account name."""
    for vendor in vendors():
        if vendor.is_named(name):
            return vendor

    return None


def quirk_for(model: str) -> Quirk | None:
    """The request-option rule with the longest prefix the model id starts with."""
    matched: Quirk | None = None
    for quirk in quirks():
        if quirk.matches(model) and (matched is None or len(quirk.prefix) > len(matched.prefix)):
            matched = quirk

    return matched


def choice(text: str) -> Choice:
    """The vendor and optional model an account name or `vendor:model` string asks for.

    Raises:
        ValueError: When the text is not a spec or names a vendor this project does not know.
    """
    wanted = spec.parse(text)
    vendor = vendor_for(wanted.vendor)
    if vendor is None:
        raise ValueError(f"unknown vendor {wanted.vendor!r}")

    return Choice(vendor, wanted.model)
