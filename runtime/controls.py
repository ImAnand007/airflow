from __future__ import annotations

from .actions import Action

# An AX role -> the short name it is read as in the element list. Only these roles get an id.
ACTIONABLE: dict[str, str] = {
    "AXButton": "button", "AXLink": "link", "AXTextField": "textfield", "AXTextArea": "textarea",
    "AXSearchField": "searchfield", "AXCheckBox": "checkbox", "AXRadioButton": "radio",
    "AXPopUpButton": "popup", "AXMenuButton": "menubutton", "AXComboBox": "combobox",
    "AXSlider": "slider", "AXRow": "row", "AXCell": "cell", "AXTab": "tab",
    "AXDisclosureTriangle": "disclosure", "AXMenuItem": "menu", "AXSwitch": "switch",
    "AXToggle": "switch", "AXIncrementor": "stepper", "AXColorWell": "colorwell",
    "AXDockItem": "dockitem", "AXDateTimeArea": "datefield", "AXDateField": "datefield",
    "AXTimeField": "datefield",
    # The container of a list, a table or an outline. It is read so that the planner sees the whole
    # thing and knows which table a cell belongs to; the rows and cells inside it are what is
    # pressed. The vendored walk (vendor/opendive/mac/walk.py) already descends into them and
    # prefers their visible rows.
    "AXTable": "table", "AXOutline": "outline", "AXList": "list", "AXBrowser": "browser",
    "AXGrid": "grid",
    "AXColumn": "column",
    # An icon-view item of a file list, or any named picture control: the icon carries the item's name.
    "AXImage": "icon", "AXIcon": "icon",
}

# Roles whose value is text the planner reads after "=".
TEXT_ROLES = {"AXTextField", "AXTextArea", "AXSearchField", "AXComboBox", "AXDateTimeArea",
              "AXDateField", "AXTimeField"}
# Roles whose number the planner reads after "=" (a slider's position, a stepper's count).
NUMBER_ROLES = {"AXSlider", "AXIncrementor"}
# A menu button or a pop-up holds the option that is chosen: it is read after "=" like a field's
# text, so the planner can see which of the fixed options is already in place before it picks one.
CHOICE_ROLES = {"AXPopUpButton", "AXMenuButton"}
# Controls that are on or off, and the word the planner's list says for one that is on.
STATE_WORDS = {"radio": "selected", "checkbox": "checked", "switch": "checked", "tab": "selected", "icon": "selected"}
_STATE_ROLES = {"AXRadioButton", "AXCheckBox", "AXSwitch", "AXToggle", "AXTab"}
# Controls whose AXSelected says they are the selection of what holds them.
SELECTABLE_ROLES = {"AXRow", "AXCell", "AXTab", "AXImage", "AXIcon"}
# A picture inside a page is that page's content, not one of its controls: it is left out even
# though a picture of an app's own window (an icon-view item of a file list) is read.
_PAGE_CONTENT_KINDS = frozenset({"icon"})

_TEXT_VERBS = {"select_text": "select_text", "replace_selection": "type"}
KEY_PLANS: dict[str, tuple[str, ...]] = {
    "select_all": ("select all",),
    "find": ("key cmd+f",),
    "bold": ("key cmd+b",),
    "italic": ("key cmd+i",),
    "underline": ("key cmd+u",),
    "save": ("key cmd+s",),
}


def short_kind(role: str, subrole: str = "") -> str | None:
    """The short name a control of this role is read as, or None when nothing is acted on: a
    search-field subrole wins over the role (macOS gives a date or a time field the AXTextField
    role; those keep the role's name and show their value the same way)."""
    return ACTIONABLE.get("AXSearchField" if subrole == "AXSearchField" else role)


def kind_for(role: str, subrole: str, in_web: bool) -> str | None:
    """The short name a node is read as, or None when it is not a control: a picture inside a page
    is its content."""
    kind = short_kind(role, subrole)
    return None if kind in _PAGE_CONTENT_KINDS and in_web else kind


def opens_a_menu(role: str, kind: str, in_web: bool) -> bool:
    """Whether pressing this control shows a list of options: a choice, or a header of the menu bar a page draws."""
    return role in CHOICE_ROLES or (kind == "menu" and in_web)


def has_value(role: str) -> bool:
    """Whether what this control holds is shown to the planner after "="."""
    return role in TEXT_ROLES or role in NUMBER_ROLES or role in CHOICE_ROLES


def number_text(value: int | float) -> str:
    """A control's number as one short token: 200.0 is written 200, 0.5 stays 0.5."""
    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)


def is_on(role: str, value: object) -> bool:
    """Whether a tab, a radio button, a checkbox or a switch is the one chosen or ticked."""
    return role in _STATE_ROLES and reports_selected(value)


def reports_selected(value: object) -> bool:
    """Whether an AXSelected attribute says the control is the selection: the bridge reports a true
    as a boolean and sometimes as the number 1 or its string."""
    if isinstance(value, str):
        return value.strip() == "1"

    return isinstance(value, (int, float)) and value == 1


def reports_enabled(value: object) -> bool:
    """Whether an AXEnabled attribute says the control takes input. A missing one is enabled (the
    executor checks again before acting), and the bridge sometimes reports a false as the number 0
    or as its string, which a plain `is not False` reads as enabled."""
    if value is None:
        return True

    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no")

    return bool(value)


def reports_focused(value: object) -> bool:
    """Whether an AXFocused attribute says the keyboard is in the control. The bridge reports a
    true focus as a boolean and sometimes as the number 1 or its string."""
    if value is True:
        return True

    return isinstance(value, (int, str)) and not isinstance(value, bool) and str(value).strip() == "1"


def reports_read_only(value: object) -> bool:
    """Whether an AXReadOnly attribute says the control refuses edits. A missing one is not
    read-only, and the bridge sometimes reports a true as the number 1 or as its string."""
    if value is None:
        return False

    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")

    return bool(value)


def plan(intent: str, text: str = "") -> tuple[str, ...]:
    """The bounded lines that work a control from the keyboard, or () when nothing plans `intent`."""
    verb = _TEXT_VERBS.get(intent)
    if verb is None:
        return KEY_PLANS.get(intent, ())

    if text.splitlines() != [text]:
        return ()

    return (Action(verb, text=text).line(),)
