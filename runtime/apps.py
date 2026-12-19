"""Installed apps by any of their names, so "Notas", "Notes" and "notes.app" all resolve.

The index holds, for every .app bundle in the usual folders, its file name and its
localized display name. Matching is accent- and case-insensitive, exact first, then fuzzy
(speech recognition misspells names: "espotifai").
"""
from __future__ import annotations

import difflib
import os
from functools import lru_cache

from .host import appcatalog
from .lang import available, fold

APP_DIRS = ("/Applications", "/System/Applications", "/System/Applications/Utilities",
            "/Applications/Utilities", os.path.expanduser("~/Applications"))
# Bundles outside those folders that a person would still ask for by name.
EXTRA_APPS = ("/System/Library/CoreServices/Finder.app",)


@lru_cache(maxsize=1)
def _system_index() -> dict[str, str]:
    """{folded name: bundle path}"""
    try:
        from Foundation import NSFileManager
        fm = NSFileManager.defaultManager()
    except Exception:
        fm = None
    out: dict[str, str] = {}
    found = []
    for d in APP_DIRS:
        try:
            found += [os.path.join(d, n) for n in os.listdir(d) if n.endswith(".app")]
        except OSError:
            continue
    for path in found + [p for p in EXTRA_APPS if os.path.isdir(p)]:
        if True:
            n = os.path.basename(path)
            keys = {n[:-4]}
            if fm is not None:
                try:
                    shown = str(fm.displayNameAtPath_(path))
                    keys.add(shown[:-4] if shown.endswith(".app") else shown)
                except Exception:
                    pass
            keys |= _localized_names(path)
            for k in keys:
                out.setdefault(fold(k), path)
    return out


def index() -> dict[str, str]:
    """Return folded app names mapped to bundle paths from the selected catalogue or installed apps."""
    catalog = appcatalog.current()
    if catalog is not None:
        return catalog.index()
    return _system_index()


def _localized_names(app_path: str) -> set:
    """The app's names in the languages of the installed packs, whatever the system language is:
    Contents/Resources/InfoPlist.loctable holds {locale: {CFBundleDisplayName, CFBundleName}}."""
    import plistlib
    out: set = set()
    try:
        with open(os.path.join(app_path, "Contents", "Resources", "InfoPlist.loctable"), "rb") as f:
            table = plistlib.load(f)
    except Exception:
        return out
    codes = tuple(available())
    for locale, d in table.items():
        if isinstance(d, dict) and locale.split("_")[0].split("-")[0] in codes:
            for key in ("CFBundleDisplayName", "CFBundleName"):
                v = d.get(key)
                if isinstance(v, str) and v.strip():
                    out.add(v.strip())
    return out


def resolve(name: str, cutoff: float = 0.72, prefix: bool = True) -> tuple[str, str] | None:
    """(bundle path, how) for a spoken or written app name; None when nothing is close."""
    idx = index()
    k = fold(name).strip()
    if k.endswith(".app"):
        k = k[:-4]
    if k in idx:
        return idx[k], "exact"
    hit = [n for n in idx if n.startswith(k) or k.startswith(n)] if prefix and len(k) >= 4 else []
    if len(hit) == 1:
        return idx[hit[0]], "prefix"
    close = difflib.get_close_matches(k, list(idx), n=1, cutoff=cutoff)
    if close:
        return idx[close[0]], "fuzzy"
    return None


def is_browser(app_path: str) -> bool:
    """Is this bundle one of the browsers of data/fast.yaml?"""
    catalog = appcatalog.current()
    if catalog is not None:
        return catalog.is_browser(app_path)

    try:
        from Foundation import NSBundle
        from .fast import config
        b = NSBundle.bundleWithPath_(app_path)
        return b is not None and str(b.bundleIdentifier() or "") in (config().get("browser_bundles") or [])
    except Exception:
        return False
