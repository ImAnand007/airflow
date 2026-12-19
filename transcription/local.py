import os
import stat
from collections.abc import Mapping
from typing import Protocol

MODEL_CONFIG_FILE = "config.json"
MODEL_WEIGHTS_FILE = "model.safetensors"
OFFLINE_ENVIRONMENT_VARIABLE = "HF_HUB_OFFLINE"
OFFLINE_TRUE_VALUES = frozenset({"1", "ON", "YES", "TRUE"})


class SnapshotLookup(Protocol):
    def __call__(self, name: str, /, *, local_files_only: bool) -> str: ...


class LocalModelUnavailable(FileNotFoundError):
    pass


def cached_model(name: str, lookup: SnapshotLookup | None = None) -> str:
    """Resolve an optional hearing's repository to a local directory before loading it."""
    if lookup is None:
        from huggingface_hub import snapshot_download

        lookup = snapshot_download

    return lookup(name, local_files_only=True)


def is_hugging_face_offline(environment: Mapping[str, str]) -> bool:
    """Whether the standard Hugging Face offline setting forbids downloads."""
    setting = environment.get(OFFLINE_ENVIRONMENT_VARIABLE)

    return setting is not None and setting.strip().upper() in OFFLINE_TRUE_VALUES


def is_nonempty_regular_file(path: str) -> bool:
    """Whether path is a non-empty regular file, following symbolic links."""
    try:
        status = os.stat(path)
    except OSError:
        return False

    return stat.S_ISREG(status.st_mode) and status.st_size > 0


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
        folder = cached_model(name, lookup)
    except (OSError, ValueError):
        return None

    return folder or None
