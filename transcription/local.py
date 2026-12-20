import os
from collections.abc import Mapping
from functools import partial
from typing import Protocol

from .installed import MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE, installed_model_folder, is_nonempty_regular_file

OFFLINE_ENVIRONMENT_VARIABLE = "HF_HUB_OFFLINE"
OFFLINE_TRUE_VALUES = frozenset({"1", "ON", "YES", "TRUE"})
NON_MODEL_FILE_IGNORE_PATTERNS = (
    "README.md",
    ".gitattributes",
    "assets/*.png",
    "tests/audio/*.wav",
)


class SnapshotLookup(Protocol):
    def __call__(self, name: str, /, *, local_files_only: bool) -> str: ...


class SnapshotDownload(Protocol):
    def __call__(
        self, name: str, /, *, local_files_only: bool, ignore_patterns: list[str]
    ) -> str: ...


class LocalModelUnavailable(FileNotFoundError):
    pass


def cached_model(
    name: str,
    lookup: SnapshotLookup | None = None,
    *,
    installed_root: str | None = None,
) -> str:
    """Resolve an optional hearing's repository to a local directory before loading it.

    Args:
        name: Configured repository name.
        lookup: Local-only cache lookup; the Hugging Face snapshot lookup when omitted.
        installed_root: Explicit root for installed model folders; skipped for an explicit lookup when omitted.

    Returns:
        The installed optional folder, or the locally cached snapshot directory.
    """
    if lookup is None or installed_root is not None:
        root = installed_root if installed_root is not None else _default_installed_root()
        installed = installed_model_folder(name, root)

        if installed is not None:
            return installed

    return _cached_repository_folder(name, lookup)


def build_hugging_face_lookup(snapshot_download: SnapshotDownload) -> SnapshotLookup:
    """Build the local-only cache lookup that skips repository prose and test assets."""

    return partial(snapshot_download, ignore_patterns=list(NON_MODEL_FILE_IGNORE_PATTERNS))


def _default_installed_root() -> str:
    from runtime import models

    return models.home()


def _cached_repository_folder(name: str, lookup: SnapshotLookup | None) -> str:
    if lookup is None:
        from huggingface_hub import snapshot_download

        lookup = build_hugging_face_lookup(snapshot_download)

    return lookup(name, local_files_only=True)


def is_hugging_face_offline(environment: Mapping[str, str]) -> bool:
    """Whether the standard Hugging Face offline setting forbids downloads."""
    setting = environment.get(OFFLINE_ENVIRONMENT_VARIABLE)

    return setting is not None and setting.strip().upper() in OFFLINE_TRUE_VALUES


def is_complete_model_folder(folder: str) -> bool:
    """Whether folder holds non-empty config.json and model.safetensors files."""
    return all(
        is_nonempty_regular_file(os.path.join(folder, filename))
        for filename in (MODEL_CONFIG_FILE, MODEL_WEIGHTS_FILE)
    )


def resolve_model_source(
    name: str,
    lookup: SnapshotLookup | None = None,
    *,
    is_offline: bool = False,
) -> str:
    """Resolve where to load a speech model from before calling the loader.

    Args:
        name: Configured repository name or explicit local model directory.
        lookup: Local-only cache lookup; the Hugging Face snapshot lookup when omitted.
        is_offline: Whether the standard offline setting forbids downloading the model.

    Returns:
        The explicit or cached local directory, or the configured name when a download is allowed.

    Raises:
        LocalModelUnavailable: The configured name is not available locally while offline.
    """
    if os.path.isdir(name):
        return name

    folder = _cached_model_folder(name, lookup)

    if folder is not None and is_complete_model_folder(folder):
        return folder

    if is_offline:
        raise LocalModelUnavailable(
            f"speech model {name!r} is not available locally and "
            f"{OFFLINE_ENVIRONMENT_VARIABLE}=1 forbids downloading it; install the packed speech "
            "weights or download the model into the Hugging Face cache while online"
        )

    return name


def _cached_model_folder(name: str, lookup: SnapshotLookup | None) -> str | None:
    try:
        folder = _cached_repository_folder(name, lookup)
    except (OSError, ValueError):
        return None

    return folder or None
