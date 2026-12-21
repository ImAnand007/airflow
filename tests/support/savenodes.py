from __future__ import annotations

from dataclasses import dataclass

WINDOW_TITLE = "nota"
OTHER_WINDOW_TITLE = "Other"


@dataclass(frozen=True)
class Shape:
    home: str
    document: str = ""
    document_missing: bool = False
    save_as: str = "option"
    name_field: bool = True
    window: bool = True
    cancel_button: bool = True


def nodes(shape: Shape) -> dict:
    """The accessibility tree a save scene serves: a document window, its panel and its menus."""
    window = {"AXRole": "AXWindow", "AXSubrole": "AXStandardWindow", "AXTitle": WINDOW_TITLE,
              "AXFrame": [0, 0, 800, 600], "AXChildren": ["editor"], "AXDocument": shape.document}
    if shape.document_missing:
        del window["AXDocument"]
    return {
        "app": {"AXFocusedWindow": "window" if shape.window else None, "AXMenuBar": "menu bar"},
        "window": window,
        "editor": {"AXRole": "AXTextArea", "AXTitle": WINDOW_TITLE, "AXValue": "hola",
                   "AXFrame": [0, 50, 800, 550]},
        "other window": {"AXRole": "AXWindow", "AXSubrole": "AXDialog", "AXTitle": OTHER_WINDOW_TITLE,
                         "AXFrame": [100, 100, 400, 200], "AXChildren": ["other field"]},
        "other field": {"AXRole": "AXTextField", "AXTitle": "Note", "AXValue": "", "AXFocused": False,
                        "AXFrame": [120, 140, 200, 22]},
        "panel": {"AXRole": "AXSheet", "AXIdentifier": "save-panel", "AXFrame": [200, 100, 400, 300],
                  "AXChildren": ["split"], "AXParent": "window"},
        "split": {"AXRole": "AXSplitGroup", "AXFrame": [200, 100, 400, 300],
                  "AXChildren": _split_children(shape), "AXParent": "panel"},
        "name": {"AXRole": "AXTextField", "AXIdentifier": "saveAsNameTextField", "AXTitle": "Save As",
                 "AXValue": "", "AXFocused": False, "AXFrame": [220, 120, 200, 22], "AXParent": "split"},
        "where": {"AXRole": "AXPopUpButton", "AXTitle": "Where", "AXValue": shape.home,
                  "AXFrame": [220, 150, 200, 22], "AXParent": "split"},
        "save": {"AXRole": "AXButton", "AXSubrole": "AXDefaultButton", "AXTitle": "Save",
                 "AXFrame": [540, 360, 60, 22], "AXParent": "split"},
        "cancel": {"AXRole": "AXButton", "AXSubrole": "AXCancelButton", "AXTitle": "Cancel",
                   "AXFrame": [460, 360, 70, 22], "AXParent": "split"},
        "folder": {"AXRole": "AXSheet", "AXIdentifier": "GoToWindow", "AXFrame": [300, 150, 400, 120],
                   "AXChildren": ["close folder", "path"], "AXParent": "panel"},
        "close folder": {"AXRole": "AXButton", "AXSubrole": "AXCloseButton", "AXTitle": "Close",
                         "AXFrame": [680, 160, 20, 20], "AXParent": "folder"},
        "path": {"AXRole": "AXTextField", "AXIdentifier": "PathTextField", "AXTitle": "Go to folder",
                 "AXFocused": False, "AXFrame": [320, 170, 300, 22], "AXParent": "folder"},
        "replace": {"AXRole": "AXSheet", "AXFrame": [300, 150, 400, 120],
                    "AXChildren": ["replace text", "replace cancel", "replace button"]},
        "replace text": {"AXRole": "AXStaticText", "AXValue": "",
                         "AXFrame": [320, 170, 340, 22]},
        "replace cancel": {"AXRole": "AXButton", "AXSubrole": "AXCancelButton", "AXTitle": "Cancel",
                           "AXFrame": [320, 240, 60, 22]},
        "replace button": {"AXRole": "AXButton", "AXSubrole": "AXDefaultButton", "AXTitle": "Replace",
                           "AXFrame": [400, 240, 80, 22]},
        "modal": {"AXRole": "AXSheet", "AXFrame": [300, 150, 400, 120],
                  "AXChildren": ["modal text", "modal button"]},
        "modal text": {"AXRole": "AXStaticText", "AXValue": "the file could not be written",
                       "AXFrame": [320, 170, 340, 22]},
        "modal button": {"AXRole": "AXButton", "AXSubrole": "AXDefaultButton", "AXTitle": "OK",
                         "AXFrame": [400, 240, 80, 22]},
        "password": {"AXRole": "AXTextField", "AXSubrole": "AXSecureTextField", "AXTitle": "Password",
                     "AXFocused": False, "AXFrame": [320, 300, 200, 22]},
        "menu bar": {"AXRole": "AXMenuBar", "AXChildren": ["file menu"]},
        "file menu": {"AXRole": "AXMenuBarItem", "AXTitle": "File", "AXChildren": ["file items"]},
        "file items": {"AXRole": "AXMenu", "AXChildren": _file_items(shape.save_as)},
        "save item": {"AXRole": "AXMenuItem", "AXTitle": "Save", "AXEnabled": True,
                      "AXMenuItemCmdChar": "S", "AXMenuItemCmdModifiers": 0},
        "duplicate item": {"AXRole": "AXMenuItem", "AXTitle": "Duplicate", "AXEnabled": True,
                           "AXMenuItemCmdChar": "S", "AXMenuItemCmdModifiers": 1},
        "save as item": {"AXRole": "AXMenuItem", "AXTitle": "Save As", "AXEnabled": True,
                         "AXMenuItemCmdChar": "S",
                         "AXMenuItemCmdModifiers": 3 if shape.save_as == "option" else 1},
    }


def _file_items(save_as: str) -> list[str]:
    """The items of the app's file menu: the save item, and the save-as entry it offers."""
    items = ["save item"]
    if save_as == "option":
        items += ["duplicate item", "save as item"]
    elif save_as == "plain":
        items.append("save as item")
    elif save_as == "alternate":
        items.append("duplicate item")

    return items


def _split_children(shape: Shape) -> list[str]:
    """The panel's controls: the name field and the cancel button are optional in a test scene."""
    children = ["name"] if shape.name_field else []
    children += ["where", "save"]
    if shape.cancel_button:
        children.append("cancel")

    return children
