from __future__ import annotations

import unicodedata
from functools import cache
from dataclasses import dataclass

SUPPRESSED_TOKEN_BIAS = -1e4
SCRIPT_NAME_PREFIXES = {"latin": "LATIN", "greek": "GREEK", "cyrillic": "CYRILLIC", "cjk": "CJK"}


@dataclass(frozen=True)
class VoiceProfile:
    scripts: tuple[str, ...]
    prior: tuple[str, ...] = ()
    penalty: float = 0.0


def voice_profile(settings: dict, language: str, preferred: str) -> VoiceProfile:
    """Constrain explicit languages and softly favor the system script in automatic mode."""
    scripts = tuple(settings.get("scripts") or ())
    active = preferred if language == "auto" else language
    groups = settings.get("language_scripts", {})
    native = {script for script, codes in groups.items() if active in codes}
    if not native:
        return VoiceProfile(scripts)

    allowed = tuple(script for script in scripts if script in native or script == "latin")
    if language != "auto":
        return VoiceProfile(allowed or scripts)

    return VoiceProfile(scripts, allowed, float(settings.get("other_script_penalty", 0)))


def script_prefixes(scripts: tuple) -> tuple[str, ...]:
    """Unicode name prefixes of the allowed scripts; an unknown name is an error."""
    prefixes = []
    for script in scripts:
        prefix = SCRIPT_NAME_PREFIXES.get(script)
        if prefix is None:
            known = ", ".join(sorted(SCRIPT_NAME_PREFIXES))
            raise ValueError(f"unknown script {script!r}; known scripts: {known}")
        prefixes.append(prefix)
    return tuple(prefixes)


def has_letter_outside_scripts(token: str, prefixes: tuple[str, ...]) -> bool:
    """Whether a token has a letter whose Unicode name does not start with an allowed script."""
    for character in token:
        if not unicodedata.category(character).startswith("L"):
            continue
        if not unicodedata.name(character, "").startswith(prefixes):
            return True
    return False


@cache
def _language_prefixes(code: str) -> tuple[str, ...]:
    from . import config

    settings = config().get("multilingual", {})
    return script_prefixes(voice_profile(settings, code, code).scripts)


def unexpected_script(text: str, code: str) -> bool:
    """Allow both native writing and Latin brand names in a spoken command."""
    prefixes = _language_prefixes(code)
    return bool(prefixes) and has_letter_outside_scripts(text, prefixes)


def banned_token_mask(vocabulary: list[str], scripts: tuple) -> list[bool]:
    """One flag per vocabulary token plus the blank; True means the token is never chosen."""
    if not scripts:
        return [False] * (len(vocabulary) + 1)
    prefixes = script_prefixes(scripts)
    banned = [has_letter_outside_scripts(token, prefixes) for token in vocabulary]
    banned.append(False)
    return banned


class MaskedJoint:
    def __init__(self, joint, banned: list[bool], penalty: float = SUPPRESSED_TOKEN_BIAS):
        self.penalty = penalty
        self.joint = joint
        self.banned = banned
        self.bias = None

    def __call__(self, encoder_output, predictor_output):
        output = self.joint(encoder_output, predictor_output)
        return output + self._bias_for(output).astype(output.dtype)

    def _bias_for(self, output):
        if self.bias is None or self.bias.shape[0] != output.shape[-1]:
            self.bias = self._build_bias(output.shape[-1])
        return self.bias

    def _build_bias(self, length: int):
        import mlx.core as mx
        values = [self.penalty if flag else 0.0 for flag in self.banned]
        values.extend([0.0] * (length - len(values)))
        return mx.array(values, dtype=mx.float32)


def apply_script_mask(model, scripts: tuple, penalty: float = SUPPRESSED_TOKEN_BIAS) -> None:
    """Apply a hard mask or a soft prior before token selection."""
    banned = banned_token_mask(model.vocabulary, scripts)
    if not any(banned):
        return
    model.joint = MaskedJoint(model.joint, banned, penalty)
