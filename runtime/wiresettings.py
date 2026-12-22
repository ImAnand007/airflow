from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    language: str = "auto"
    activation: str = "hold"
    hold_key: str = "right_option"
    cloud: str = "auto"
    account: str = "auto"
    background: bool = True
    show_targets: bool = True
    look: bool = True
    mode: str = "act"
    speak_replies: bool = True
    conversation: str = "off"
    look_always: bool = True
    judge: bool = True
    judge_model: str = ""
    look_strict: bool = False
    idle_release: bool = True
    metrics: bool = True
    most_usd: float = 10.0
    shipped_skills: bool = True
    conversation_failed: bool | None = None


@dataclass(frozen=True)
class Changes:
    language: str | None = None
    activation: str | None = None
    hold_key: str | None = None
    cloud: str | None = None
    account: str | None = None
    background: bool | None = None
    show_targets: bool | None = None
    look: bool | None = None
    mode: str | None = None
    speak_replies: bool | None = None
    conversation: str | None = None
    look_always: bool | None = None
    judge: bool | None = None
    judge_model: str | None = None
    look_strict: bool | None = None
    idle_release: bool | None = None
    metrics: bool | None = None
    most_usd: float | None = None
    shipped_skills: bool | None = None
