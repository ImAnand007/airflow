"""Where an API key comes from: the environment, else the login keychain.

The agent decides by itself when a request needs the cloud model, so the key has to be
there without the user starting anything from a terminal. It is kept in the macOS keychain
(service "freefall"), never in a file of the project. Every key name is one of the vendors'
`key_env` values in `data/providers.yaml`. A key stored before the rename, under the service
"che", is still read; it is never copied or moved to the new service.

    key = secrets.get("OPENROUTER_API_KEY")
    secrets.store("OPENROUTER_API_KEY", key)       # once
    python -m runtime.secrets OPENROUTER_API_KEY   # the same, reading the key from standard input
"""
from __future__ import annotations

import os
import subprocess
import sys

SERVICE = "freefall"
LEGACY_SERVICE = "che"
SECURITY = "/usr/bin/security"
ITEM_NOT_FOUND = 44
USAGE = "usage: python -m runtime.secrets NAME   (the key is read from standard input)"


def allowed_names() -> tuple[str, ...]:
    """The key names this build reads: every vendor's key name in data/providers.yaml."""
    from .providers import registry

    return registry.key_names()


def get(name: str, run=subprocess.run, environ=None) -> str | None:
    """The key called `name`, or None when it is nowhere."""
    env = os.environ if environ is None else environ
    if env.get(name):
        return env[name]

    return _find(SERVICE, name, run) or _find(LEGACY_SERVICE, name, run)


def _find(service: str, name: str, run) -> str | None:
    try:
        r = run([SECURITY, "find-generic-password", "-s", service, "-a", name, "-w"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None

    value = (r.stdout or "").strip()
    return value if r.returncode == 0 and value else None


def stored(name: str, run=subprocess.run) -> bool:
    """Check item metadata only, without requesting passwords or considering shell variables."""
    for service in (SERVICE, LEGACY_SERVICE):
        try:
            result = run([SECURITY, "find-generic-password", "-s", service, "-a", name],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return False
        if result.returncode == 0:
            return True
        if result.returncode != ITEM_NOT_FOUND:
            return False

    return False


def store(name: str, value: str, run=subprocess.run) -> bool:
    """Keep the key in the login keychain under Freefall's service, replacing an older one there.

    A failure gives False and nothing else: the error's text holds the command, and the command holds the key.
    """
    try:
        r = run([SECURITY, "add-generic-password", "-U", "-s", SERVICE, "-a", name, "-w", value], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False

    return r.returncode == 0


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print(USAGE, file=sys.stderr)
        return 2
    names = allowed_names()
    if args[0] not in names:
        print(f"unknown key name {args[0]!r}; one of {', '.join(names)}", file=sys.stderr)
        return 2
    value = sys.stdin.readline().strip()
    if not value or not store(args[0], value):
        print("the key was not stored", file=sys.stderr)
        return 1
    print(f"{args[0]} stored in the keychain (service {SERVICE!r})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
