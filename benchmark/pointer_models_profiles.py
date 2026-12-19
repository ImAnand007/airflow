from __future__ import annotations

from dataclasses import dataclass

DEFAULT_GRID: tuple[float, float] = (1000.0, 1000.0)
HOLO_PROMPT = (
    "Localize an element on the GUI image according to the provided target and output a click position. "
    'You must output a valid JSON following the format: {"x": int, "y": int}. '
    "Your target is: {target}"
)
VENUS_PROMPT = (
    'Outline the position corresponding to the instruction: click on "{target}". '
    "The output should be only [x1,y1,x2,y2]."
)


@dataclass(frozen=True)
class PointerProfile:
    model_id: str
    prompt: str
    grid: tuple[float, float]
    is_experimental: bool = False


PROFILES: dict[str, PointerProfile] = {
    "inclusionAI/UI-Venus-1.5-2B": PointerProfile(
        "inclusionAI/UI-Venus-1.5-2B", VENUS_PROMPT, DEFAULT_GRID,
    ),
    "Hcompany/Holo-3.1-0.8B": PointerProfile(
        "Hcompany/Holo-3.1-0.8B", HOLO_PROMPT, DEFAULT_GRID,
    ),
    "Hcompany/Holo-3.1-4B": PointerProfile(
        "Hcompany/Holo-3.1-4B", HOLO_PROMPT, DEFAULT_GRID, is_experimental=True,
    ),
    "Hcompany/Holo-3.1-9B": PointerProfile(
        "Hcompany/Holo-3.1-9B", HOLO_PROMPT, DEFAULT_GRID, is_experimental=True,
    ),
}


def profile_for(model_id: str) -> PointerProfile:
    """Return the pointer profile with the requested model id.

    Args:
        model_id: Model identifier listed in PROFILES.

    Returns:
        The prompt template, answer grid and status of the profile.

    Raises:
        ValueError: If the model id has no profile.
    """
    profile = PROFILES.get(model_id)
    if profile is None:
        known = ", ".join(PROFILES)

        raise ValueError(f"unknown pointer profile {model_id!r}; choose one of {known}")

    return profile
