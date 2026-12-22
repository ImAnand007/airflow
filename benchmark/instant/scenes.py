from __future__ import annotations

from collections.abc import Sequence
from functools import cache
from urllib.parse import urlsplit

import yaml

from benchmark.instant.cases import FOLDER
from runtime.fast import config
from runtime.lang import fold
from vendor.opendive.mac.ax import MacReader

PROCESS_ID, WINDOW_NUMBER = 4242, 7
WINDOW = [0.0, 0.0, 1200.0, 900.0]
ROLES = {"button": "AXButton", "link": "AXLink", "checkbox": "AXCheckBox", "row": "AXRow", "popup": "AXPopUpButton",
         "field": "AXTextField", "focus": "AXTextArea"}
LANDMARKS = ("navigation", "main")
OPENED_RESULTS = ("First video of the new page", "Second video of the new page", "Third video of the new page")


@cache
def fixtures() -> dict:
    """The apps and the screens of data/eval/instant/scenes.yaml."""
    return yaml.safe_load((FOLDER / "scenes.yaml").read_text(encoding="utf-8"))


def app_path(name: str) -> str:
    """Where a made-up app would be installed."""
    return f"/fixture/{name}.app"


class Apps:
    def index(self) -> dict[str, str]:
        """The names every made-up app goes by."""
        return {fold(name): app_path(app) for app, about in fixtures()["apps"].items()
                for name in (app, *about.get("names", ()))}

    def default_browser(self) -> str | None:
        """The browser an address opens in."""
        return app_path("Safari")

    def default_for_path(self, path: str) -> str | None:
        """No file of this Mac is ever opened."""
        return None

    def is_browser(self, app_path: str) -> bool:
        """Whether the app is one of the known browsers."""
        name = fold(app_path.rsplit("/", 1)[-1].removesuffix(".app"))
        return name in {fold(browser) for browser in config()["browser_apps"]}


class Screen:
    def __init__(self, scene: str, language: str) -> None:
        self._language = language
        described = fixtures()["scenes"][scene]
        bundle, name, *address = described["front"]
        self.bundle, self.name, self.address = bundle, name, address[0] if address else ""
        self._groups = {group: described.get(group, []) for group in ("window", *LANDMARKS)}
        self.nodes: dict[str, dict] = {}
        self._build()

    def visit(self, address: str) -> None:
        """Show another page: a short list of results of that address."""
        if not self.address:
            self.bundle, self.name = "com.apple.Safari", "Safari"
        self.address = address
        host = urlsplit(address).netloc
        links = [["link", label, f"https://{host}/watch?v={number}"] for number, label in enumerate(OPENED_RESULTS)]
        self._groups = {"window": [], "navigation": [], "main": links}
        self._build()

    def _build(self) -> None:
        self.nodes = {"app": {"AXFocusedWindow": "window", "AXMenuBar": None}}
        inside = self._add("window", 0)
        self.nodes["window"] = {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": self.name,
                                "AXFrame": WINDOW, "AXWindowNumber": WINDOW_NUMBER, "AXChildren": inside}
        if not self.address:
            return

        landmarks = []
        for order, landmark in enumerate(LANDMARKS):
            children = self._add(landmark, 1 + order)
            self.nodes[landmark] = {"AXRole": "AXGroup", "AXSubrole": f"AXLandmark{landmark.title()}",
                                    "AXFrame": WINDOW, "AXChildren": children}
            landmarks.append(landmark)
        self.nodes["page"] = {"AXRole": "AXWebArea", "AXTitle": self.name, "AXURL": self.address,
                              "AXFrame": WINDOW, "AXChildren": landmarks}
        inside.append("page")

    def _add(self, group: str, band: int) -> list[str]:
        handles = []
        for number, (kind, label, *address) in enumerate(self._groups[group]):
            handle = f"{group} {number}"
            handles.append(handle)
            self.nodes[handle] = {
                "AXRole": ROLES[kind], "AXTitle": label if isinstance(label, str) else label[self._language],
                "AXEnabled": True, "AXFocused": kind == "focus", "AXURL": address[0] if address else None,
                "AXFrame": [40.0, 20.0 + band * 200 + number * 24, 400.0, 20.0]}

        return handles


class Backend:
    last_error = 0

    def __init__(self, screen: Screen) -> None:
        self._screen = screen

    def app_element(self, pid: int) -> str:
        """The handle of the only app."""
        return "app"

    def pid_of(self, element: object) -> int:
        """The process of every element."""
        return PROCESS_ID

    def attr_raw(self, element: object, name: str) -> object:
        """One attribute of a made-up node."""
        return self._screen.nodes.get(element, {}).get(name)

    def attr(self, element: object, name: str) -> object:
        """One attribute of a made-up node."""
        return self.attr_raw(element, name)

    def attrs(self, element: object, names: Sequence[str]) -> dict:
        """Several attributes of a made-up node."""
        return {name: self.attr_raw(element, name) for name in names}

    def set_attr(self, element: object, name: str, value: object) -> int:
        """Nothing of a made-up screen is changed this way."""
        return 0


class Reader(MacReader):
    def __init__(self, screen: Screen) -> None:
        self.screen, self.ax = screen, Backend(screen)

    def front(self) -> dict:
        """The app in front."""
        return {"name": self.screen.name, "bundle_id": self.screen.bundle, "pid": PROCESS_ID,
                "path": app_path(self.screen.name), "regular": True}

    def actual_front(self) -> dict:
        """The app in front."""
        return self.front()

    def pump(self, seconds: float = 0.05) -> None:
        """A made-up screen needs no time."""
