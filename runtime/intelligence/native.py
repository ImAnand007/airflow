from __future__ import annotations

from functools import lru_cache
from pathlib import Path

TABLE_PATH = Path(__file__).resolve().parents[2] / "data" / "model_names.yaml"


def native_model(account: str, model: str) -> str:
    """The real model id a native wire is told for one of the catalog's short names.

    Args:
        account: Account whose native names are read.
        model: A catalog model id, which may be a short name for the account's own wire.

    Returns:
        The real model id the table gives for the short name, or the model itself when it has none.
    """
    return _table().get(account, {}).get(model, model)


@lru_cache(maxsize=1)
def _table() -> dict[str, dict[str, str]]:
    if not TABLE_PATH.is_file():
        return {}

    import yaml

    payload = yaml.safe_load(TABLE_PATH.read_text(encoding="utf-8")) or {}
    if not isinstance(payload, dict):
        raise ValueError("the native model table must be a mapping of accounts")

    return {str(account): _names(names) for account, names in payload.items() if isinstance(names, dict)}


def _names(names: dict[object, object]) -> dict[str, str]:
    return {str(short): str(real) for short, real in names.items()}
