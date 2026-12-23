from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from . import lang, unaided
from .panes import PRIVACY_PANE, accessibility_pane

if TYPE_CHECKING:
    from .host import ScreenReader

LABEL_WIDTH = 25
RUN_COMMAND = ".venv/bin/python -m runtime"
DEFAULT_KEY = "OPENROUTER_API_KEY"
SELECTOR_MISSING = "not installed: rules run everyday commands (documentation/SETUP.md: model packs)"
NO_ACCOUNT = "none chosen"


class Speech(Enum):
    INSTALLED = "installed"
    DOWNLOADED_ON_START = "the first start downloads it, about 2.5 GB"
    MISSING = "MISSING, and offline mode forbids downloading it (HF_HUB_OFFLINE)"


@dataclass(frozen=True)
class Account:
    name: str = ""
    is_ready: bool = False
    key: str = DEFAULT_KEY  # empty for a program, which signs in by itself

    def describe(self) -> str:
        """The account that takes what the rules leave, and whether it can be asked."""
        if not self.name:
            return NO_ACCOUNT

        return f"{self.name} ({'ready' if self.is_ready else 'NOT READY: no key stored or program not installed'})"


@dataclass(frozen=True)
class Findings:
    permissions: dict[str, bool | None]
    has_selector: bool
    speech: Speech
    account: Account
    release: str | None = None  # of macOS, which names its panes; this Mac's own when None

    def refused(self) -> list[str]:
        """The panes of System Settings where a permission that is needed was not given."""
        panes = {"accessibility": accessibility_pane(self.release), "input_monitoring": "Input Monitoring",
                 "microphone": "Microphone"}

        return [pane for name, pane in panes.items() if self.permissions.get(name) is False]


def report(findings: Findings, code: str) -> list[str]:
    """What is here, what that leaves working, and the next step.

    Args:
        findings: What was found on this Mac.
        code: Language the person is told things in.
    """
    selector = "installed" if findings.has_selector else SELECTOR_MISSING
    lines = [_row("input monitoring", _state(findings.permissions.get("input_monitoring"))),
             _row("local selector", selector),
             _row("speech model", findings.speech.value),
             _row("account", findings.account.describe())]
    if not findings.has_selector:
        lines.append(unaided.start_words(code, findings.account.is_ready))

    return [*lines, "", f"next step: {next_step(findings)}"]


def next_step(findings: Findings) -> str:
    """The one thing to do now, the first that stands in the way."""
    refused = findings.refused()
    if refused:
        return f"allow this terminal in {PRIVACY_PANE} > {refused[0]}, open it again and repeat this check"
    if findings.speech is Speech.MISSING:
        return "unset HF_HUB_OFFLINE for the first start, or put the speech pack in models/stt"
    if not findings.has_selector and not findings.account.is_ready:
        if not findings.account.key:
            return (f"install the {findings.account.name} program and sign in to it\n"
                    f"           or start with the rules alone: {RUN_COMMAND}")

        return (f"store a key with: printf '%s\\n' \"your-key\" | {RUN_COMMAND}.secrets {findings.account.key}\n"
                f"           or start with the rules alone: {RUN_COMMAND}")

    return f"start it with {RUN_COMMAND}, hold right Option (or the key you chose) and speak"


def examine() -> Findings:
    """Look at this Mac. Nothing is loaded, downloaded or asked of a provider."""
    import action
    import transcription

    from . import permissions

    is_installed, is_download = transcription.is_installed(), transcription.is_download_needed()
    speech = Speech.INSTALLED if is_installed else Speech.DOWNLOADED_ON_START if is_download else Speech.MISSING

    return Findings(permissions.status(), action.trained(), speech, _account())


def _account() -> Account:
    from . import cloud, providers
    from .errors import BrainError
    from .providers import registry
    from .wiretypes import PROGRAM_ACCOUNTS

    name = cloud.planner_name()
    if name == "none" or not cloud.allowed():
        return Account()

    vendor = registry.vendor_for(name.partition(":")[0])
    try:
        provider = providers.choose(name)
    except BrainError:
        provider = None

    key = "" if name in PROGRAM_ACCOUNTS else getattr(vendor, "key_env", None) or DEFAULT_KEY

    return Account(name, provider is not None and provider.usable(), key)


def _row(label: str, value: str) -> str:
    return f"{label:<{LABEL_WIDTH}}: {value}"


def _state(is_granted: bool | None) -> str:
    return {True: "ok", False: f"MISSING ({PRIVACY_PANE} > Input Monitoring)", None: "not known"}[is_granted]


def run(reader: ScreenReader, code: str) -> int:
    """Print what Airflow needs on this Mac, what is here and the next step.

    Args:
        reader: The host's screen reader, asked only for its permission and the app in front.
        code: Language code or "auto", for what is told to the person.

    Returns:
        The exit code: 0 when every permission is given and there is a microphone.
    """
    from . import captureprobe, failuretrace, host

    is_trusted = reader.trusted()
    missing = f"MISSING ({PRIVACY_PANE} > {accessibility_pane()})"
    print(_row("accessibility permission", "ok" if is_trusted else missing))

    checked = captureprobe.probe(host.current().pixels, _front(reader))
    print(_row("screen capture", f"{checked.result.value} ({checked.ms:.0f} ms)"))
    if checked.result is captureprobe.Result.PERMISSION_DENIED:
        pane = host.current().permissions.settings_url("screen_recording")
        print(f"  grant Screen Recording in System Settings ({pane}); macOS ties the permission "
              "to the app build, so a rebuilt app must be granted again")

    print(_row("language packs", ", ".join(lang.available())))
    print(_row("last failure", failuretrace.last()))
    microphone = _microphone()
    print(_row("microphone", microphone or "MISSING"))

    findings = examine()
    print("\n".join(report(findings, lang.told_in(code))))

    return 0 if is_trusted and microphone and not findings.refused() else 1


def _front(reader: ScreenReader) -> dict | None:
    try:
        return reader.front()
    except Exception:  # noqa: BLE001  a front that cannot be read is no window to capture
        return None


def _microphone() -> str:
    """The name of the microphone in use, or nothing when there is none."""
    try:
        import sounddevice

        return str(sounddevice.query_devices(kind="input")["name"])
    except Exception:  # noqa: BLE001  no audio library, no device: either way there is nothing to listen with
        return ""
