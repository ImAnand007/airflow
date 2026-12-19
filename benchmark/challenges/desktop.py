from functools import cache
from pathlib import Path

import yaml

from runtime.fast import Router
from runtime.lang import ROOT, fold


@cache
def fixtures() -> dict:
    """Read the simulated desktop independently of the production site catalog."""
    path = Path(ROOT, "data", "eval", "challenges", "desktop.yaml")

    return yaml.safe_load(path.read_text(encoding="utf-8"))


@cache
def router(language: str) -> Router:
    """Return the shared fixture router that resolves only fictional application paths."""
    apps = {fold(name): f"/fixture/{name}.app" for name in fixtures()["apps"]}
    localized = fixtures()[language]["apps"]
    apps.update({fold(label): f"/fixture/{name}.app" for label, name in localized.items()})
    rules = Router(apps_index=lambda: apps, apps_resolve=lambda *args, **kwargs: None)
    rules.browser_path = lambda: None
    rules.pack(language).folders.clear()

    return rules
