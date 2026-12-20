from __future__ import annotations

import re
from dataclasses import dataclass

VENDOR_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]*\Z")
MODEL_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]*\Z")
MAXIMUM_LENGTH = 200


@dataclass(frozen=True)
class Spec:
    vendor: str
    model: str | None = None


def parse(text: str) -> Spec:
    """Read `vendor` or `vendor:model`, keeping the model's own case.

    Args:
        text: The account name or spec string, such as `"groq"` or `"groq:some-model"`.

    Returns:
        The vendor and the model it names, or None for the model when it names none.

    Raises:
        ValueError: When the text is empty, too long, or not a vendor with an optional model.
    """
    if not isinstance(text, str):
        raise ValueError("a planner account must be text")

    trimmed = text.strip()
    if not trimmed or len(trimmed) > MAXIMUM_LENGTH:
        raise ValueError(f"invalid planner account {text!r}")

    vendor, separator, model = trimmed.partition(":")
    vendor = vendor.lower()
    if not VENDOR_PATTERN.fullmatch(vendor):
        raise ValueError(f"invalid vendor {vendor!r}")
    if not separator:
        return Spec(vendor)
    if not MODEL_PATTERN.fullmatch(model):
        raise ValueError(f"invalid model {model!r}")

    return Spec(vendor, model)


def render(spec: Spec) -> str:
    """The text `parse` reads back into this spec."""
    return spec.vendor if spec.model is None else f"{spec.vendor}:{spec.model}"
