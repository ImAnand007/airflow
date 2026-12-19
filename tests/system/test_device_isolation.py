from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from runtime.audio import CHUNK, SR, Mic
from runtime.host import devices, taps
from runtime.safety import StopFlag
from runtime.stop import EscapeWatcher

ROOT = Path(__file__).resolve().parent.parent.parent

_ISOLATED_CHECK = """
import sys
from runtime.host import devices, taps

class DeniedAccess:
    def is_denied(self) -> bool:
        return True
class FakeBridge:
    def open_input(self, capture, request):
        return object()

request = devices.InputRequest(16000, 1280)
devices.open_input(lambda samples: None, request, bridge=FakeBridge())
assert "sounddevice" not in sys.modules
taps.use_platform_access(DeniedAccess())
devices.use_microphone_access(DeniedAccess())
for call in (taps.platform, lambda: devices.open_input(lambda samples: None, request, bridge=FakeBridge())):
    try:
        call()
    except PermissionError:
        continue
    raise SystemExit("device access was not denied")
leaked = [name for name in ("Quartz", "sounddevice") if name in sys.modules]
if leaked:
    raise SystemExit("loaded forbidden modules: " + ", ".join(leaked))
"""


_ISOLATED_MICROPHONE_CHECK = """
import sys

class DeniedAccess:
    def is_denied(self) -> bool:
        return True

class ForbiddenSoundDevice:
    def find_spec(self, name, path=None, target=None):
        if name == "sounddevice":
            raise SystemExit("reached the real audio module")
        return None

sys.meta_path.insert(0, ForbiddenSoundDevice())

from runtime.audio import Mic, MicrophoneUnavailable
from runtime.host import devices
from runtime.holdcapture import default_input

devices.use_microphone_access(DeniedAccess())

try:
    Mic()
except MicrophoneUnavailable as error:
    assert isinstance(error.__cause__, PermissionError), error.__cause__
else:
    raise SystemExit("microphone opening was not denied")

try:
    default_input(lambda samples: None)
except PermissionError:
    pass
else:
    raise SystemExit("default input opening was not denied")

assert "sounddevice" not in sys.modules
"""


class _PermissiveAccess:
    def is_denied(self) -> bool:
        return False


class _FakeStream:
    def __init__(self) -> None:
        self.active = False
        self.calls: list[str] = []

    def start(self) -> None:
        self.calls.append("start")
        self.active = True

    def stop(self) -> None:
        self.calls.append("stop")
        self.active = False

    def close(self) -> None:
        self.calls.append("close")


class _RecordingBridge:
    def __init__(self) -> None:
        self.requests: list[object] = []

    def open_input(self, capture: object, request: object) -> object:
        self.requests.append(request)
        return object()


class _FakePlatform:
    kCGSessionEventTap = 0
    kCGHeadInsertEventTap = 0
    kCGEventTapOptionListenOnly = 1
    kCGEventKeyDown = 10

    def CGEventMaskBit(self, kind: int) -> int:
        return 1 << kind

    def CGEventTapCreate(self, *arguments: object) -> None:
        return None


def test_event_platform_access_is_denied_in_tests() -> None:
    with pytest.raises(PermissionError, match="event platform"):
        taps.platform()


def test_microphone_opening_is_denied_in_tests() -> None:
    with pytest.raises(PermissionError, match="microphone"):
        devices.open_input(lambda samples: None, devices.InputRequest(SR, CHUNK))


def test_permissive_gates_cannot_replace_test_denial() -> None:
    taps.use_platform_access(_PermissiveAccess())
    devices.use_microphone_access(_PermissiveAccess())

    assert taps.is_platform_access_denied() is True
    assert devices.is_microphone_access_denied() is True


def test_denied_microphone_blocks_an_injected_opening_bridge() -> None:
    bridge = _RecordingBridge()

    with pytest.raises(PermissionError, match="microphone"):
        devices.open_input(lambda samples: None, devices.InputRequest(SR, CHUNK), bridge=bridge)

    assert bridge.requests == []


def test_denied_devices_never_load_quartz_or_sounddevice() -> None:
    result = subprocess.run([sys.executable, "-c", _ISOLATED_CHECK], cwd=ROOT, capture_output=True, text=True)

    assert result.returncode == 0, result.stdout.strip() or result.stderr.strip()


def test_denied_microphone_paths_fail_closed_without_loading_real_audio() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _ISOLATED_MICROPHONE_CHECK], cwd=ROOT, capture_output=True, text=True
    )

    assert result.returncode == 0, result.stdout.strip() or result.stderr.strip()


def test_injected_stream_is_used_even_when_microphone_access_is_denied() -> None:
    stream = _FakeStream()

    with Mic(stream=stream):
        pass

    assert stream.calls == ["start", "stop", "close"]


def test_explicitly_injected_event_platform_still_watches_without_real_platform() -> None:
    stop = StopFlag()
    watcher = EscapeWatcher(stop)

    watcher._run(_FakePlatform())

    assert stop.is_set() and not watcher.is_healthy


def test_denied_event_platform_fails_a_stop_watcher_closed() -> None:
    stop = StopFlag()
    watcher = EscapeWatcher(stop)

    with pytest.raises(PermissionError, match="event platform"):
        watcher._run()

    assert not watcher.is_healthy and stop.is_set()
