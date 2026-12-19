from typing import Protocol


class SnapshotLookup(Protocol):
    def __call__(self, name: str, /, *, local_files_only: bool) -> str: ...


def cached_model(name: str, lookup: SnapshotLookup | None = None) -> str:
    """Resolve an optional hearing's repository to a local directory before loading it."""
    if lookup is None:
        from huggingface_hub import snapshot_download

        lookup = snapshot_download

    return lookup(name, local_files_only=True)
