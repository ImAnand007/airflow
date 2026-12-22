"""Turn a web page's HTML into a screen: the same Snapshot shape the selector trains on.

    snap = snapshot_from_html(html, url, shell)      # one page, as a browser window
    html = fetch(url)                                # a public page, no cookies, no credentials
    for sid, url in pages(sites): ...                # the catalogue's pages
    python -m training.html_screens                  # fetch, convert and save the usable ones

The selector model reads "screens": what a window offers, as elements (links, buttons, fields)
with their names. Only 80 were captured from the Mac's accessibility tree, which is too few to
train on, so this module reads public pages' HTML into the same shape: the same kinds and AX
roles, the same 80-character names, the same regions.

It models what a browser exposes, best effort, and is not a browser: it never runs scripts, so a
page that is an empty shell until JavaScript runs yields almost no elements and `usable` rejects
it. `html.parser` is enough and ships with Python, so there is no new dependency. Parsing is
tolerant by construction: the tree is built from the parser's events, and a tag that never closes
simply leaves its ancestors open, so malformed pages do not raise.
"""
from __future__ import annotations

import argparse
import os
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from html.parser import HTMLParser

import yaml

from runtime.axtree import ROOT, Element, Snapshot

from . import screens

APP = {"name": "Safari", "bundle_id": "com.apple.Safari"}
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
      "(KHTML, like Gecko) Version/17.0 Safari/605.1.15")
ACCEPT_LANGUAGE = "es-AR,es;q=0.9,en;q=0.8"
MAX_BYTES = 3 * 1024 * 1024
MAX_LABEL = 80
MAX_TEXTS = 60
MAX_PAGE_ELEMENTS = 260
MIN_NAMED = 12
MAX_NAMED = 600
LANGUAGE, QUERY = "en", "notebook"    # the edition and the neutral query of the catalogue's search pages

# Never on the page: their content is code, not what a user can act on, and `<head>` is metadata.
SKIP_TAGS = {"script", "style", "noscript", "template", "svg", "head"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
             "param", "source", "track", "wbr"}
TEXT_TAGS = {"h1", "h2", "h3", "h4", "p", "li", "span", "div"}
TEXT_FIELDS = {"textfield", "searchfield", "textarea", "securefield"}
# A form control a `<label for>` or a wrapping `<label>` can name. Links and buttons are not.
FIELDS = TEXT_FIELDS | {"checkbox", "radio", "popup"}
LANDMARKS = {"main": "main", "nav": "navigation", "header": "banner",
             "footer": "contentinfo", "aside": "complementary"}
ROLE_LANDMARKS = {"main": "main", "navigation": "navigation", "banner": "banner",
                  "contentinfo": "contentinfo", "complementary": "complementary",
                  "search": "search"}
BUTTON_TYPES = {"submit", "button", "reset", "image"}
TEXT_INPUT_TYPES = {"text", "email", "tel", "url", "number", "password", ""}
# Browsers close these before opening the next one; without it an unclosed `<li>` would swallow
# the rest of the list and the converter would see one item instead of many. `body` closes an
# unclosed `head` for the same reason.
AUTO_CLOSE = {"li": {"li"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "tr": {"tr"},
              "td": {"td", "th"}, "th": {"td", "th"}, "option": {"option"}, "p": {"p"},
              "body": {"head"}}

_WS = re.compile(r"\s+")


def _collapse(text: str) -> str:
    return _WS.sub(" ", text).strip()


class _Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag: str, attrs: dict, parent: _Node | None):
        self.tag = tag
        self.attrs = attrs
        self.children: list = []          # _Node or str, in document order
        self.parent = parent


class _Tree(HTMLParser):
    """An element tree from the parser's events, tolerant of anything a page can be."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("#document", {}, None)
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        closes = AUTO_CLOSE.get(tag)
        if closes:
            for i in range(len(self.stack) - 1, 0, -1):
                if self.stack[i].tag in closes:
                    del self.stack[i:]
                    break
        node = _Node(tag, _attrs(attrs), self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(_Node(tag, _attrs(attrs), self.stack[-1]))

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if data:
            self.stack[-1].children.append(data)


def _attrs(attrs: list) -> dict:
    return {name: value or "" for name, value in attrs}


def _nodes(root: _Node):
    """Every element below `root`, in document order."""
    stack = list(reversed(root.children))
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            continue
        yield node
        stack.extend(reversed(node.children))


def _hidden(node: _Node) -> bool:
    if node.tag in SKIP_TAGS:
        return True
    a = node.attrs
    if "hidden" in a or ("type" in a and a["type"].strip().lower() == "hidden"):
        return True
    if (a.get("aria-hidden") or "").strip().lower() == "true":
        return True
    style = (a.get("style") or "").lower().replace(" ", "")
    return "display:none" in style or "visibility:hidden" in style


def _hidden_ancestor(node: _Node) -> bool:
    while node is not None:
        if _hidden(node):
            return True
        node = node.parent
    return False


def _roles(node: _Node) -> list[str]:
    return (node.attrs.get("role") or "").lower().split()


def _content(node: _Node) -> str:
    """The text a browser would read for a name: descendant text plus the alt of images.

    Parts are joined with a space because the accessible-name algorithm separates each child's
    contribution, and whitespace is collapsed once at the end anyway.
    """
    parts: list[str] = []
    stack = list(reversed(node.children))
    while stack:
        child = stack.pop()
        if isinstance(child, str):
            parts.append(child)
        elif child.tag == "img":
            alt = _collapse(child.attrs.get("alt") or "")
            if alt:
                parts.append(alt)
        elif child.tag not in SKIP_TAGS:
            stack.extend(reversed(child.children))
    return " ".join(parts)


def _region(node: _Node, inherited: str) -> str:
    if node.tag in LANDMARKS:
        return LANDMARKS[node.tag]
    for role in _roles(node):
        if role in ROLE_LANDMARKS:
            return ROLE_LANDMARKS[role]
    return inherited


def _is_buttonish(node: _Node) -> bool:
    tag, typ = node.tag, (node.attrs.get("type") or "").strip().lower()
    return tag == "button" or (tag == "input" and typ in BUTTON_TYPES) or "button" in _roles(node)


def _classify(node: _Node) -> tuple[str, str, str, bool]:
    """(kind, AX role, subrole, secure) for an actionable element, or ("", ...) for none."""
    tag, a = node.tag, node.attrs
    typ = (a.get("type") or "").strip().lower()
    roles = _roles(node)
    if tag == "summary" or ("aria-haspopup" in a and _is_buttonish(node)):
        return "menubutton", "AXMenuButton", "", False
    if tag == "a" and "href" in a:
        return "link", "AXLink", "", False
    if tag == "button" or (tag == "input" and typ in BUTTON_TYPES) or "button" in roles:
        return "button", "AXButton", "", False
    if (tag == "input" and typ == "search") or "searchbox" in roles:
        return "searchfield", "AXTextField", "AXSearchField", False
    if (tag == "input" and typ in TEXT_INPUT_TYPES) or "textbox" in roles:
        if typ == "password":
            return "securefield", "AXTextField", "", True
        return "textfield", "AXTextField", "", False
    if tag == "textarea":
        return "textarea", "AXTextArea", "", False
    if tag == "select" or "combobox" in roles or "listbox" in roles:
        return "popup", "AXPopUpButton", "", False
    if (tag == "input" and typ == "checkbox") or "checkbox" in roles or "switch" in roles:
        return "checkbox", "AXCheckBox", "", False
    if (tag == "input" and typ == "radio") or "radio" in roles:
        return "radio", "AXRadioButton", "", False
    if "tab" in roles:
        return "tab", "AXRadioButton", "AXTabButton", False
    return "", "", "", False


def _disabled(node: _Node) -> bool:
    a = node.attrs
    return "disabled" in a or (a.get("aria-disabled") or "").strip().lower() == "true"


def _own_text(node: _Node) -> str:
    parts = []
    if node.tag == "input" and (node.attrs.get("type") or "").strip().lower() == "image":
        parts.append(node.attrs.get("alt") or "")           # an image button names itself by its alt
    parts.append(_content(node))
    return _collapse(" ".join(parts))


def _labelledby(value: str, by_id: dict) -> str:
    parts = []
    for ref in value.split():
        target = by_id.get(ref)
        if target is not None:
            text = _collapse(_content(target))
            if text:
                parts.append(text)
    return _collapse(" ".join(parts))


def _wrapping_label(node: _Node) -> str:
    parent = node.parent
    while parent is not None:
        if parent.tag == "label":
            return _collapse(_content(parent))
        parent = parent.parent
    return ""


def _name(node: _Node, kind: str, labels_for: dict, by_id: dict) -> str:
    a = node.attrs
    for value in (_collapse(a.get("aria-label") or ""), _labelledby(a.get("aria-labelledby") or "", by_id)):
        if value:
            return value[:MAX_LABEL]
    if kind in FIELDS:
        for value in (labels_for.get(a.get("id") or "", ""), _wrapping_label(node)):
            if value:
                return value[:MAX_LABEL]
    for value in (_own_text(node), _collapse(a.get("placeholder") or ""), _collapse(a.get("title") or "")):
        if value:
            return value[:MAX_LABEL]
    if kind == "button":
        value = _collapse(a.get("value") or "")
        if value:
            return value[:MAX_LABEL]
    return ""


def _id_map(root: _Node) -> dict:
    out: dict = {}
    for node in _nodes(root):
        nid = node.attrs.get("id")
        if nid and nid not in out:
            out[nid] = node
    return out


def _labels(root: _Node) -> dict:
    """`<label for=id>` texts, keyed by the id they name. Hidden labels do not name anything."""
    out: dict = {}
    for node in _nodes(root):
        target = node.attrs.get("for")
        if node.tag == "label" and target and not _hidden_ancestor(node):
            text = _collapse(_content(node))
            if text:
                out[target] = _collapse(out.get(target, "") + " " + text)
    return out


def _has_element_child(node: _Node) -> bool:
    return any(not isinstance(c, str) for c in node.children)


def _walk(root: _Node, labels_for: dict, by_id: dict) -> tuple[list[Element], list[str]]:
    """Page elements in document order, and the visible static texts between them."""
    elements: list[Element] = []
    texts: list[str] = []
    seen: set[str] = set()
    stack = [(c, "", False) for c in reversed(root.children)]
    while stack:
        node, region, in_control = stack.pop()
        if isinstance(node, str) or _hidden(node):
            continue
        region = _region(node, region)
        kind, role, subrole, secure = _classify(node)
        if kind:
            label = _name(node, kind, labels_for, by_id)
            if label or kind in TEXT_FIELDS:
                elements.append(Element(id=len(elements) + 1, role=role, kind=kind, label=label,
                                        subrole=subrole, enabled=not _disabled(node), secure=secure,
                                        in_web=True, region=region))
            in_control = True
        elif node.tag in TEXT_TAGS and not in_control and not _has_element_child(node):
            text = _collapse(_content(node))
            if text and text not in seen:
                seen.add(text)
                texts.append(text[:MAX_LABEL])
        for child in reversed(node.children):
            stack.append((child, region, in_control))
    return elements, texts[:MAX_TEXTS]


def _title(root: _Node) -> str:
    for node in _nodes(root):
        if node.tag == "title":
            return _collapse(_content(node))
    return ""


def _shell_elements(shell: Snapshot, offset: int) -> list[Element]:
    """The browser's own chrome (toolbar, menus) after the page's elements, ids continuing.

    Menus stay last, the way a real window lists its menu bar.
    """
    chrome = [e for e in shell.elements if not e.in_web]
    ordered = [e for e in chrome if e.kind != "menu"] + [e for e in chrome if e.kind == "menu"]
    return [replace(e, id=i) for i, e in enumerate(ordered, offset + 1)]


def snapshot_from_html(html: str, url: str, shell: Snapshot | None = None) -> Snapshot:
    """One page as a Snapshot: its elements in document order, then a browser shell if given.

    `url` is kept in the snapshot's stats for provenance; the elements come only from the HTML.
    """
    tree = _Tree()
    try:
        tree.feed(html)
        tree.close()
    except Exception:  # noqa: BLE001  a page must never stop the run: keep whatever was parsed
        pass
    root = tree.root
    by_id = _id_map(root)
    labels_for = _labels(root)
    elements, texts = _walk(root, labels_for, by_id)
    if shell is not None:
        elements = elements + _shell_elements(shell, len(elements))
    return Snapshot(app=dict(APP), window=_title(root), elements=elements, texts=texts,
                    stats={"url": url})


def _is_html(content_type: str) -> bool:
    media = content_type.split(";", 1)[0].strip().lower()
    return media in ("", "text/html", "application/xhtml+xml")


def _charset(content_type: str) -> str | None:
    for part in content_type.split(";")[1:]:
        key, _, value = part.partition("=")
        if key.strip().lower() == "charset":
            return value.strip().strip('"').strip("'") or None
    return None


def _decode(data: bytes, charset: str | None) -> str:
    if charset:
        try:
            return data.decode(charset, "replace")
        except LookupError:
            pass
    return data.decode("utf-8", "replace")


def fetch(url: str, timeout: float = 15.0) -> str | None:
    """A public page as text, or None on any error or a non-HTML content type.

    No cookies and no credentials are ever sent. At most 3 MB are read; a truncated page is fine
    because the parser tolerates it.
    """
    request = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": ACCEPT_LANGUAGE,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type") or ""
            if not _is_html(content_type):
                return None
            data = response.read(MAX_BYTES)
    except Exception:  # noqa: BLE001  any network failure is a skipped page, never a crash
        return None
    return _decode(data, _charset(content_type))


def search_url(template: str, style: str | None, query: str) -> str:
    """The search template with `{q}` filled in, encoded the way the site wants it, in the edition of LANGUAGE."""
    if style == "dashes":
        encoded = urllib.parse.quote(query.replace(" ", "-"), safe="")
    elif style == "percent":
        encoded = urllib.parse.quote(query, safe="")
    else:
        encoded = urllib.parse.quote_plus(query, safe="")
    return template.replace("{language}", LANGUAGE).replace("{q}", encoded)


def pages(sites: list[dict]) -> list[tuple[str, str]]:
    """(screen id, url) for the catalogue: each home page, and its results page when it has one."""
    out: list[tuple[str, str]] = []
    for site in sites:
        out.append((f"html-{site['id']}", site["url"]))
        if site.get("search"):
            out.append((f"html-{site['id']}-search", search_url(site["search"], site.get("search_style"), QUERY)))
    return out


def usable(snap: Snapshot) -> bool:
    """A page worth training on: enough named page elements, but not an unbounded page."""
    named = sum(1 for e in snap.elements if e.in_web and e.label)
    return MIN_NAMED <= named <= MAX_NAMED


def _load_shell() -> Snapshot | None:
    try:
        _, snap = screens.load("safari-empty")
        return snap
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _convert(item: tuple[str, str], shell: Snapshot | None) -> tuple[str, str, Snapshot | None, str]:
    sid, url = item
    html = fetch(url)
    if html is None:
        return sid, url, None, "fetch failed"
    try:
        snap = snapshot_from_html(html, url, shell)
    except Exception as e:  # noqa: BLE001  one bad page must not stop the run
        return sid, url, None, f"{type(e).__name__}"
    if not usable(snap):
        return sid, url, None, "not usable"
    return sid, url, snap, ""


def _cut(snap: Snapshot, limit: int = MAX_PAGE_ELEMENTS) -> Snapshot:
    """At most `limit` page elements, in document order; the browser shell is kept whole."""
    page = [e for e in snap.elements if e.in_web]
    shell = [e for e in snap.elements if not e.in_web]
    return Snapshot(app=snap.app, window=snap.window, texts=snap.texts,
                    elements=page[:limit] + shell, stats=snap.stats)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.html_screens")
    ap.add_argument("--only", action="append", help="site id from data/sites.yaml (repeatable)")
    ap.add_argument("--limit", type=int, help="at most this many pages (home + search)")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args(argv)
    with open(os.path.join(ROOT, "data", "sites.yaml"), encoding="utf-8") as f:
        sites = yaml.safe_load(f) or []
    if a.only:
        wanted = set(a.only)
        sites = [s for s in sites if s["id"] in wanted]
    todo = pages(sites)
    if a.limit:
        todo = todo[:a.limit]
    shell = _load_shell()
    with ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        results = list(pool.map(lambda item: _convert(item, shell), todo))
    kept = 0
    for sid, url, snap, why in results:
        if snap is None:
            print(f"  {sid:28s} skipped: {why}", flush=True)
            continue
        snap = _cut(snap)
        screens.save(snap, sid, "train", {"url": url, "html": True})
        kept += 1
        print(f"  {sid:28s} {len(snap.elements):4d} elements", flush=True)
    print(f"{kept} screens saved of {len(todo)} pages")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
