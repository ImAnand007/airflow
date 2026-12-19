from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass

MACHO_MAGICS = (
    b"\xfe\xed\xfa\xce",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
    b"\xca\xfe\xba\xbf",
    b"\xbf\xba\xfe\xca",
)


@dataclass(frozen=True)
class Signature:
    identity: str
    entitlements: str


class SigningError(RuntimeError):
    pass


def is_macho(path: str) -> bool:
    """Whether the file starts with a Mach-O or universal binary signature."""
    try:
        with open(path, "rb") as file:
            return file.read(4) in MACHO_MAGICS
    except OSError:
        return False


def macho_files(root: str) -> Iterator[str]:
    """Every regular Mach-O file under `root`, in a stable order."""
    for base, _directories, names in os.walk(root):
        for name in sorted(names):
            path = os.path.join(base, name)
            if os.path.islink(path):
                continue
            if is_macho(path):
                yield path


def sign_tree(root: str, signature: Signature,
              run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> list[str]:
    """Sign every Mach-O file under `root` with a hardened runtime and the entitlements.

    Args:
        root: The runtime folder to walk.
        signature: The identity to sign with and the entitlements file the signature carries.
        run: Runs one command; a test passes a fake.

    Returns:
        The paths signed, in the order they were signed.

    Raises:
        SigningError: `codesign` is not on PATH, or it refused a file.
    """
    codesign = shutil.which("codesign")
    if codesign is None:
        raise SigningError("codesign is not on PATH")

    signed: list[str] = []
    for path in macho_files(root):
        completed = run(codesign_arguments(codesign, path, signature), capture_output=True, text=True)
        if completed.returncode != 0:
            raise SigningError(f"codesign refused {path}: {completed.stderr.strip()}")
        signed.append(path)
    return signed


def codesign_arguments(codesign: str, path: str, signature: Signature) -> list[str]:
    """The argument list that signs one file with a hardened runtime and a timestamp."""
    return [codesign, "--force", "--sign", signature.identity, "--options", "runtime", "--timestamp",
            "--entitlements", signature.entitlements, path]
