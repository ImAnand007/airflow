import json
import os
import re
import stat
from collections.abc import Mapping

MODEL_CONFIG_FILE = "config.json"
MODEL_WEIGHTS_FILE = "model.safetensors"
RESERVED_INSTALLED_FOLDERS = frozenset({"selector", "prefilter", "stt"})
REPOSITORY_COMPONENT_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\Z")
WEIGHT_FILE_EXTENSIONS = (".safetensors", ".npz", ".bin", ".pt", ".pth", ".ckpt", ".gguf", ".onnx")
SHARD_INDEX_SUFFIX = ".index.json"
PARTIAL_FILE_SUFFIX = ".part"
EARLYBIRD_FOLDER_NAME = "earlybird-29m"
EARLYBIRD_FILES = (
    MODEL_CONFIG_FILE,
    "generation_config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "earlybird.safetensors",
)


def installed_model_folder(name: str, root: str) -> str | None:
    """Return the complete optional model folder installed under root for a repository name."""
    folder_name = _installed_folder_name(name)
    if folder_name is None:
        return None

    folder = os.path.join(root, folder_name)
    if not _is_safe_installed_folder(root, folder):
        return None

    return folder if _is_complete_installed_folder(folder, folder_name) else None


def _installed_folder_name(name: str) -> str | None:
    if "\0" in name:
        return None

    components = name.split("/")
    if len(components) > 2:
        return None

    if any(REPOSITORY_COMPONENT_PATTERN.fullmatch(component) is None for component in components):
        return None

    folder_name = components[-1]
    if folder_name.casefold() in RESERVED_INSTALLED_FOLDERS:
        return None

    return folder_name


def _is_safe_installed_folder(root: str, folder: str) -> bool:
    return not os.path.islink(folder) and os.path.isdir(folder) and _is_inside_folder(root, folder)


def _is_complete_installed_folder(folder: str, folder_name: str) -> bool:
    if _has_partial_file(folder):
        return False

    if folder_name.casefold() == EARLYBIRD_FOLDER_NAME:
        return all(_safe_file_path(folder, filename) is not None for filename in EARLYBIRD_FILES)

    return (
        _safe_file_path(folder, MODEL_CONFIG_FILE) is not None
        and _has_model_weights(folder)
    )


def _has_partial_file(folder: str) -> bool:
    for _base, directories, files in os.walk(folder, followlinks=False):
        if any(name.endswith(PARTIAL_FILE_SUFFIX) for name in (*directories, *files)):
            return True

    return False


def _has_model_weights(folder: str) -> bool:
    try:
        names = os.listdir(folder)
    except OSError:
        return False

    index_names = [name for name in names if name.endswith(SHARD_INDEX_SUFFIX)]
    if index_names:
        return all(_has_complete_shard_index(folder, name) for name in index_names)

    return any(
        name.endswith(WEIGHT_FILE_EXTENSIONS) and _safe_file_path(folder, name) is not None
        for name in names
    )


def _has_complete_shard_index(folder: str, index_name: str) -> bool:
    index_path = _safe_file_path(folder, index_name)
    if index_path is None:
        return False

    try:
        with open(index_path, encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, ValueError):
        return False

    weight_map = document.get("weight_map") if isinstance(document, Mapping) else None
    if not isinstance(weight_map, Mapping) or not weight_map:
        return False

    return all(
        isinstance(shard, str)
        and shard.endswith(WEIGHT_FILE_EXTENSIONS)
        and _safe_file_path(folder, shard) is not None
        for shard in set(weight_map.values())
    )


def _safe_file_path(folder: str, relative_path: str) -> str | None:
    if not _is_safe_relative_path(relative_path):
        return None

    path = os.path.join(folder, *relative_path.split("/"))
    if not _is_inside_folder(folder, path):
        return None

    return path if is_nonempty_regular_file(path) else None


def _is_safe_relative_path(relative_path: str) -> bool:
    if not relative_path or os.path.isabs(relative_path):
        return False

    if "\\" in relative_path or "\0" in relative_path:
        return False

    return all(component not in ("", ".", "..") for component in relative_path.split("/"))


def _is_inside_folder(folder: str, path: str) -> bool:
    folder_real = os.path.realpath(folder)
    path_real = os.path.realpath(path)

    try:
        return os.path.commonpath((folder_real, path_real)) == folder_real and path_real != folder_real
    except ValueError:
        return False


def is_nonempty_regular_file(path: str) -> bool:
    """Whether path is a non-empty regular file, following symbolic links."""
    try:
        status = os.stat(path)
    except OSError:
        return False

    return stat.S_ISREG(status.st_mode) and status.st_size > 0
