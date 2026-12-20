from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, replace

from . import activation


DEFAULT_LANGUAGE = "auto"
DEFAULT_MODE = "act"
LEGACY_MODE_KEY = "mode"
DEFAULT_SPEAK_REPLIES = True
DEFAULT_CONVERSATION = "off"
DEFAULT_LOOK_ALWAYS = True
DEFAULT_IDLE_RELEASE = True
DEFAULT_METRICS = True
MODES = ("act", "guide")
CONVERSATIONS = ("off", "gemini", "openai")
PREFERENCE_FIELDS = ("background", "show_targets", "look", "browser_commands", "mode", "speak_replies",
                     "conversation", "look_always", "judge", "judge_model", "look_strict",
                     "idle_release", "metrics")


@dataclass(frozen=True)
class Preferences:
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
    private_apps: tuple[str, ...] = ()
    private_sites: tuple[str, ...] = ()
    language: str = DEFAULT_LANGUAGE


_CURRENT: Preferences | None = None


def reset() -> None:
    """Forget what was read, so the next call reads the file again."""
    global _CURRENT
    _CURRENT = None


def load(path: str | None = None) -> Preferences:
    """Read the saved preferences; a missing or broken file is the defaults."""
    global _CURRENT
    _CURRENT = _read(path)
    return _CURRENT


def current() -> Preferences:
    """What was last read or saved; the defaults before anything was read."""
    return _CURRENT if _CURRENT is not None else Preferences()


def save(preferences: Preferences, path: str | None = None) -> None:
    """Keep them next to the other settings, leaving every other key as it is."""
    global _CURRENT
    target = path or activation.settings_path()
    data = _other_keys(target)
    data.update(_written(preferences))
    _write(target, data)
    _CURRENT = preferences


def add_private(kind: str, value: str, path: str | None = None) -> Preferences:
    """Add one app or site to the user's list, or raise ValueError for a value that is neither."""
    from . import privacy
    normalized = privacy.normalize(kind, value)
    saved = _read(path)
    entries = saved.private_apps if kind == "app" else saved.private_sites
    preferences = replace(saved, **{f"private_{kind}s": _with(entries, normalized)})
    save(preferences, path)
    return preferences


def remove_private(kind: str, value: str, path: str | None = None) -> Preferences:
    """Drop one app or site from the user's list; removing what is not there changes nothing."""
    from . import privacy
    normalized = privacy.normalize(kind, value)
    saved = _read(path)
    entries = saved.private_apps if kind == "app" else saved.private_sites
    preferences = replace(saved, **{f"private_{kind}s": tuple(e for e in entries if e != normalized)})
    save(preferences, path)
    return preferences


def background_enabled(default: bool) -> bool:
    """Whether commands keep working in their window while another app is in front."""
    value = current().background
    return default if value is None else value


def show_targets(default: bool) -> bool:
    """Whether the pointer glides to what is about to be touched and a ring marks it."""
    value = current().show_targets
    return default if value is None else value


def look(default: bool) -> bool:
    """Whether the planner is given a picture of the surface or window in front."""
    value = current().look
    return default if value is None else value


def browser_commands() -> bool:
    """Whether browser commands may send only a final request while keeping the page hidden."""
    return current().browser_commands is True


def mode() -> str:
    """Whether Freefall acts (`act`) or only explains and points (`guide`)."""
    value = current().mode
    return DEFAULT_MODE if value is None else value


def speak_replies() -> bool:
    """Whether answers, questions and notes are spoken out loud as well as shown."""
    value = current().speak_replies
    return DEFAULT_SPEAK_REPLIES if value is None else value


def conversation() -> str:
    """The live conversation backend: `off`, `gemini` or `openai`."""
    value = current().conversation
    return DEFAULT_CONVERSATION if value is None else value


def look_always() -> bool:
    """Whether the planner is given a picture of the surface or window in front on every turn."""
    value = current().look_always
    return DEFAULT_LOOK_ALWAYS if value is None else value


def judge(default: bool) -> bool:
    """Whether a fast model checks results; the shipped setting until the person chooses."""
    value = current().judge
    return default if value is None else value


def judge_model(default: str) -> str:
    """The model the judge uses, or the given default when the person names none."""
    value = current().judge_model
    return default if value is None else value


def look_strict(default: bool) -> bool:
    """Whether private apps and sites, sensitive content and sensitive pixels block a picture."""
    value = current().look_strict
    return default if value is None else value


def idle_release() -> bool:
    """Whether idle local models are let go; false keeps them loaded."""
    value = current().idle_release
    return DEFAULT_IDLE_RELEASE if value is None else value


def metrics() -> bool:
    """Whether usage and timings are recorded on this Mac."""
    value = current().metrics
    return DEFAULT_METRICS if value is None else value


def _read(path: str | None) -> Preferences:
    try:
        with open(path or activation.settings_path(), encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return Preferences()
    if not isinstance(data, dict):
        return Preferences()
    return Preferences(
        language=_language(data.get("language")),
        background=_boolean(data.get("background")),
        show_targets=_boolean(data.get("show_targets")),
        look=_boolean(data.get("look")),
        browser_commands=_boolean(data.get("browser_commands")),
        mode=_choice(data.get(activation.AGENT_MODE_KEY), MODES) or _choice(data.get(LEGACY_MODE_KEY), MODES),
        speak_replies=_boolean(data.get("speak_replies")),
        conversation=_choice(data.get("conversation"), CONVERSATIONS),
        look_always=_boolean(data.get("look_always")),
        judge=_boolean(data.get("judge")),
        judge_model=_single_line(data.get("judge_model")),
        look_strict=_boolean(data.get("look_strict")),
        idle_release=_boolean(data.get("idle_release")),
        metrics=_boolean(data.get("metrics")),
        private_apps=_entries(data.get("private_apps"), "app"),
        private_sites=_entries(data.get("private_sites"), "site"),
    )


def _language(value: object) -> str:
    if not isinstance(value, str):
        return DEFAULT_LANGUAGE
    from . import lang
    return value if value == DEFAULT_LANGUAGE or value in lang.available() else DEFAULT_LANGUAGE


def _boolean(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _single_line(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    from .wire_values import MAXIMUM_SINGLE_LINE_LENGTH
    if len(value) > MAXIMUM_SINGLE_LINE_LENGTH or any(not character.isprintable() for character in value):
        return None

    return value


def _choice(value: object, choices: tuple[str, ...]) -> str | None:
    return value if isinstance(value, str) and value in choices else None


def _entries(value: object, kind: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    from . import privacy
    kept: list[str] = []
    for entry in value:
        try:
            normalized = privacy.normalize(kind, str(entry))
        except ValueError:
            continue
        if normalized not in kept:
            kept.append(normalized)
    return tuple(kept)


def _with(entries: tuple[str, ...], value: str) -> tuple[str, ...]:
    return entries if value in entries else (*entries, value)


def _written(preferences: Preferences) -> dict:
    values = {"language": preferences.language, "background": preferences.background,
              "show_targets": preferences.show_targets, "look": preferences.look,
              "browser_commands": preferences.browser_commands, activation.AGENT_MODE_KEY: preferences.mode,
              "speak_replies": preferences.speak_replies, "conversation": preferences.conversation,
              "look_always": preferences.look_always, "judge": preferences.judge,
              "judge_model": preferences.judge_model, "look_strict": preferences.look_strict,
              "idle_release": preferences.idle_release, "metrics": preferences.metrics}
    written = {name: value for name, value in values.items() if value is not None}
    written["private_apps"] = list(preferences.private_apps)
    written["private_sites"] = list(preferences.private_sites)
    return written


def _other_keys(path: str) -> dict:
    """Every saved key, dropping the old agent-mode key once its value migrated to its own name."""
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    if _choice(data.get(LEGACY_MODE_KEY), MODES) is not None:
        data = {key: value for key, value in data.items() if key != LEGACY_MODE_KEY}

    return data


def _write(path: str, data: dict) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=folder, prefix=".preferences-", suffix=".json")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2, sort_keys=True)
            file.write("\n")
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
