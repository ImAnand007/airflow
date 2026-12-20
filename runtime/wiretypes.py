from __future__ import annotations

from dataclasses import dataclass

from .providers import registry as provider_registry

PROTOCOL_VERSION = 1
MAX_RECORD_BYTES = 1024 * 1024
STATES = ("loading", "idle", "listening", "thinking", "acting", "stopped")
RISKS = ("send", "delete", "pay", "credentials", "terminal", "install", "model", "board")
CLOSE_REASONS = ("answered", "timeout", "cancelled")
PERMISSION_STATES = ("granted", "denied", "unknown")
ACTIVATION_MODES = ("hold", "wake", "always")
CLOUD_VALUES = ("auto", "off")
ACCOUNT_SPECIALS = ("auto", "none")
PROGRAM_ACCOUNTS = ("claude", "chatgpt")
ACCOUNT_VALUES = (*ACCOUNT_SPECIALS, *provider_registry.accounts(), *PROGRAM_ACCOUNTS)
MODE_VALUES = ("act", "guide")
CONVERSATION_VALUES = ("off", "gemini", "openai")
OVERLAY_OPS = ("ring", "draw", "note", "clear")
DRAW_SHAPES = ("circle", "box", "underline", "highlight", "arrow", "text")
SETTINGS_FIELDS = ("language", "activation", "hold_key", "cloud", "account",
                   "background", "show_targets", "look", "browser_commands",
                   "mode", "speak_replies", "conversation", "look_always")
PRIVACY_KINDS = ("app", "site")


class WireError(ValueError):
    pass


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
    private_apps: tuple[str, ...] = ()
    private_sites: tuple[str, ...] = ()


@dataclass(frozen=True)
class Vendor:
    name: str
    key_env: str | None
    local: bool
    usable: bool


@dataclass(frozen=True)
class Accounts:
    claude: bool
    chatgpt: bool
    key: bool
    vendors: tuple[Vendor, ...] = ()


@dataclass(frozen=True)
class AccountsChanged:
    accounts: Accounts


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


@dataclass(frozen=True)
class Hello:
    client: str
    client_version: str


@dataclass(frozen=True)
class Start:
    pass


@dataclass(frozen=True)
class Stop:
    pass


@dataclass(frozen=True)
class Cancel:
    pass


@dataclass(frozen=True)
class Say:
    text: str
    lang: str | None = None


@dataclass(frozen=True)
class SettingsSet:
    changes: Changes


@dataclass(frozen=True)
class KeySet:
    vendor: str
    value: str


@dataclass(frozen=True)
class ModelsList:
    vendor: str


@dataclass(frozen=True)
class Models:
    vendor: str
    ids: tuple[str, ...]


@dataclass(frozen=True)
class ConfirmReply:
    id: str
    accept: bool


@dataclass(frozen=True)
class PermissionsCheck:
    pass


@dataclass(frozen=True)
class Quit:
    pass


@dataclass(frozen=True)
class PrivacyAdd:
    kind: str
    value: str


@dataclass(frozen=True)
class PrivacyRemove:
    kind: str
    value: str


@dataclass(frozen=True)
class HistoryClear:
    pass


@dataclass(frozen=True)
class ProfileReload:
    pass


@dataclass(frozen=True)
class Ready:
    core_version: str
    settings: Settings
    languages: tuple[str, ...]
    accounts: Accounts


@dataclass(frozen=True)
class Background:
    app: str


@dataclass(frozen=True)
class State:
    value: str
    private: bool | None = None
    background: Background | None = None


@dataclass(frozen=True)
class Transcript:
    text: str
    lang: str
    final: bool


@dataclass(frozen=True)
class Action:
    line: str
    status: str
    description: str | None = None
    app: str | None = None
    step: int | None = None
    of: int | None = None
    count: int | None = None


@dataclass(frozen=True)
class Answer:
    text: str
    lang: str


@dataclass(frozen=True)
class ConfirmRequest:
    id: str
    question: str
    risk: str
    timeout_s: float
    detail: str | None = None


@dataclass(frozen=True)
class ConfirmClosed:
    id: str
    reason: str


@dataclass(frozen=True)
class Overlay:
    op: str
    frame: tuple[float, ...] | None = None
    label: str = ""
    ms: float | None = None
    shape: str = ""
    text: str = ""


@dataclass(frozen=True)
class Download:
    name: str
    done: int
    total: int


@dataclass(frozen=True)
class Permissions:
    accessibility: str
    microphone: str
    screen_recording: str
    automation: str


@dataclass(frozen=True)
class SettingsChanged:
    settings: Settings


@dataclass(frozen=True)
class Warning:
    message: str


@dataclass(frozen=True)
class Error:
    message: str
    fatal: bool


@dataclass(frozen=True)
class Bye:
    pass


@dataclass(frozen=True)
class HistoryCleared:
    entries: int


@dataclass(frozen=True)
class Level:
    value: float


@dataclass(frozen=True)
class Looked:
    app: str
    surface: bool
