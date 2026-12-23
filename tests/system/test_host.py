"""The host interface: the engine stays free of the operating system, macOS implements it.

Four things are checked, all with fakes or in a fresh interpreter, never by driving the Mac:

- importing an engine module loads no macOS framework (that is the point of the interface);
- no engine module names a platform detail of one app or of the system's own panels;
- `MacHost` has one adapter per protocol and every adapter has every method of its protocol;
- `current()` refuses a platform that has no host, naming it and pointing at documentation/PORTING.md.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent

# A platform detail in engine code: an app's bundle id, or the identifier the system's own save
# and open panels give their fields. Both belong behind the host boundary (`runtime/host/`).
BUNDLE_IDENTIFIER = re.compile(r"""['"]com\.[a-z][A-Za-z0-9]*\.[A-Za-z0-9.]+['"]""")
PANEL_FIELD_IDENTIFIERS = ("saveAsNameTextField", "PathTextField")

# The modules that decide what to do. None of them may pull a macOS framework (or a model)
# into sys.modules just by being imported: that is what keeps the engine portable.
ENGINE_MODULES = (
    "runtime.actions", "runtime.fast", "runtime.live", "runtime.session", "runtime.safety",
    "runtime.memory", "runtime.ready", "runtime.lang", "runtime.pack", "runtime.planner",
    "runtime.activation", "runtime.host.base", "runtime.host.speech", "runtime.vision",
    "transcription.base", "transcription.second", "action.prompt", "runtime.listening",
)

# What a macOS-only import looks like. torch and mlx are here too: a model backend must be
# loaded by the caller, not by a module the engine imports.
FORBIDDEN = ("AppKit", "Quartz", "ApplicationServices", "Foundation", "objc", "Vision", "mlx", "torch")

# Every module above is clean today, so no case is xfail. When one starts loading a framework,
# do not edit it in a hurry: mark its case xfail(strict=True) with the offending import in the
# reason and list it in documentation/PORTING.md as work to do.
_IMPORT_CHECK = """
import importlib, sys
importlib.import_module({module!r})
leaked = [name for name in {forbidden!r} if name in sys.modules]
if leaked:
    print(",".join(leaked))
    raise SystemExit(1)
"""


@pytest.mark.parametrize("module", ENGINE_MODULES)
def test_engine_module_imports_no_os_framework(module):
    """A fresh interpreter imports the module and reports any framework it dragged in."""
    r = subprocess.run([sys.executable, "-c", _IMPORT_CHECK.format(module=module, forbidden=FORBIDDEN)],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, f"importing {module} loads {r.stdout.strip() or r.stderr.strip()}"


# The server is the product's entry point; the default configuration is what every run reads.
# Neither may pull a torch or transformers: the encoder, the speech model and the text read from
# a window all run without them, and a runtime they were not installed in must still start.
_PRODUCT_IMPORT_CHECK = """
import importlib, sys
importlib.import_module("runtime.server")
from runtime import fast, mem
fast.config()
mem.settings()
import transcription
transcription.config()
import action.prefilter
leaked = [name for name in ("torch", "transformers") if name in sys.modules]
if leaked:
    print(",".join(leaked))
    raise SystemExit(1)
"""


def test_the_server_and_the_default_configuration_need_no_torch():
    """A fresh interpreter starts the product and reads its settings without torch."""
    r = subprocess.run([sys.executable, "-c", _PRODUCT_IMPORT_CHECK], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, f"the product imports {r.stdout.strip() or r.stderr.strip()}"


def engine_sources() -> list[Path]:
    """Every engine module: the Python sources under `runtime/`, without the host boundary."""
    runtime_root = ROOT / "runtime"

    return sorted(path for path in runtime_root.rglob("*.py")
                  if path.relative_to(runtime_root).parts[0] != "host")


def test_no_engine_module_names_a_bundle_identifier() -> None:
    """An app's bundle id is a platform detail: it belongs behind the host boundary."""
    named = [str(path.relative_to(ROOT)) for path in engine_sources()
             if BUNDLE_IDENTIFIER.search(path.read_text(encoding="utf-8"))]

    assert named == []


def test_no_engine_module_names_a_system_panel_field() -> None:
    """The identifiers the system's own panels give their fields belong behind the host boundary."""
    named = [str(path.relative_to(ROOT)) for path in engine_sources()
             if any(identifier in path.read_text(encoding="utf-8") for identifier in PANEL_FIELD_IDENTIFIERS)]

    assert named == []


# The attribute a host must have for each protocol.
PROTOCOLS = {
    "screen": "ScreenReader",
    "input": "Input",
    "apps": "Apps",
    "browser": "Browser",
    "guards": "Guards",
    "pixels": "Pixels",
    "clipboard": "Clipboard",
    "files": "Files",
    "permissions": "Permissions",
    "secrets": "Secrets",
    "audio": "Audio",
    "voice": "Voice",
}


def test_the_host_exposes_speech_output_through_the_voice_protocol() -> None:
    """The host's speech output is the voice capability, re-exported like every other protocol."""
    from runtime import host

    assert "Voice" in host.__all__
    assert host.Voice is host.base.Voice


def test_mac_host_has_one_adapter_per_protocol():
    from runtime.host.mac import MacHost
    host = MacHost()
    for attribute in PROTOCOLS:
        assert hasattr(host, attribute), f"MacHost has no {attribute}"


def test_mac_host_exposes_the_voice_capability() -> None:
    from runtime.host.mac import MacHost

    voice = MacHost().voice

    assert callable(voice.speaker) and callable(voice.audio_out) and callable(voice.voices)


def test_every_adapter_implements_its_protocol():
    from runtime.host import base
    from runtime.host.mac import MacHost
    host = MacHost()
    for attribute, name in PROTOCOLS.items():
        protocol = getattr(base, name)
        wanted = {n for n in dir(protocol) if not n.startswith("_")}
        adapter = getattr(host, attribute)
        got = {n for n in dir(adapter) if not n.startswith("_")}
        missing = wanted - got
        assert not missing, f"{attribute} ({name}) is missing {sorted(missing)}"
        for method in wanted:
            assert callable(getattr(adapter, method)), f"{attribute}.{method} is not callable"


def test_current_returns_the_mac_host_on_darwin(monkeypatch):
    from runtime import host
    from runtime.host.mac import MacHost
    monkeypatch.setattr(sys, "platform", "darwin")
    host.set_host(None)
    try:
        assert isinstance(host.current(), MacHost)
    finally:
        host.set_host(None)


def test_current_refuses_a_platform_without_a_host(monkeypatch):
    from runtime import host
    monkeypatch.setattr(sys, "platform", "win32")
    host.set_host(None)
    try:
        with pytest.raises(NotImplementedError) as raised:
            host.current()
    finally:
        host.set_host(None)
    message = str(raised.value)
    assert "win32" in message
    assert "PORTING.md" in message


def test_set_host_replaces_the_current_one():
    from runtime import host
    sentinel = object()
    host.set_host(sentinel)
    try:
        assert host.current() is sentinel
    finally:
        host.set_host(None)
