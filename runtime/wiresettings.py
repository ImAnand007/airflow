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
    browser_commands: bool = False
    mode: str = "act"
    speak_replies: bool = True
    conversation: str = "off"
    look_always: bool = True
    judge: bool = True
    judge_model: str = ""
    look_strict: bool = False
    idle_release: bool = True
    metrics: bool = True
    private_apps: tuple[str, ...] = ()
    private_sites: tuple[str, ...] = ()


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
    browser_commands: bool | None = None
    mode: str | None = None
    speak_replies: bool | None = None
    conversation: str | None = None
    look_always: bool | None = None
    judge: bool | None = None
    judge_model: str | None = None
    look_strict: bool | None = None
    idle_release: bool | None = None
    metrics: bool | None = None
