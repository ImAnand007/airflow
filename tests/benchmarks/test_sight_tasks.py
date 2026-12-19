from __future__ import annotations

import os
import re
from html.parser import HTMLParser

from benchmark import tasks as T
from runtime import lang as L
from runtime.actions import parse_line

SIGHT_FOLDER = os.path.join(L.ROOT, "benchmark", "sight")
SIGHT_TASKS_PATH = os.path.join(L.ROOT, "data", "eval", "sight_tasks.yaml")
SERVE_PREFIX = "http://127.0.0.1:4174/"
SIGHT_TAG = "sight"
NEW_PAGES = ("slider", "list", "toggle", "menu", "grid", "doubleclick")
PAGES = ("buttons", "icons", "drag", "form", "appear") + NEW_PAGES
CANVAS_TAG = "canvas"
EXCALIDRAW_URL = "https://excalidraw.com"
MATCH_CHECKS = ("url_matches", "answer_matches", "action_matches")
ADDRESS_CHECKS = ("url_contains", "url_matches")
README_PATH = os.path.join(SIGHT_FOLDER, "README.md")
CANVAS_AT_LEAST = ("Math.max(window.innerWidth, 1000)", "Math.max(window.innerHeight, 600)")
SLIDER_TOLERANCE = 5
SLIDER_TOP = 100


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.fields: list[dict] = []
        self.sources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        mapping = dict(attrs)
        self.tags.append(tag)
        if tag == "input":
            self.fields.append(mapping)
        for name in ("src", "href"):
            if mapping.get(name):
                self.sources.append(mapping[name])

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self.handle_starttag(tag, attrs)


def _sight_tasks() -> list[T.Task]:
    return T.load(SIGHT_TASKS_PATH)


def _loopback_tasks() -> list[T.Task]:
    return [task for task in _sight_tasks() if (_start_url(task) or "").startswith(SERVE_PREFIX)]


def _canvas_tasks() -> list[T.Task]:
    return [task for task in _sight_tasks() if _start_url(task) == EXCALIDRAW_URL]


def _checks(checks: tuple) -> list[tuple[str, object]]:
    found = []
    for name, arg in checks:
        if name == "any_of":
            for inner in arg:
                found.extend(_checks((inner,)))
            continue
        found.append((name, arg))
    return found


def _start_url(task: T.Task) -> str | None:
    for line in task.start:
        action = parse_line(line)
        if action is not None and action.verb == "open_url" and action.text:
            return action.text
    return None


def _page_name(url: str) -> str:
    return url[len(SERVE_PREFIX):].split("?", 1)[0].split("#", 1)[0]


def _page_files() -> list[str]:
    return sorted(name for name in os.listdir(SIGHT_FOLDER) if name.endswith(".html"))


def _parse_page(name: str) -> _Page:
    parser = _Page()
    with open(os.path.join(SIGHT_FOLDER, name), encoding="utf-8") as file:
        parser.feed(file.read())
    return parser


def _page_body(name: str) -> str:
    with open(os.path.join(SIGHT_FOLDER, name), encoding="utf-8") as file:
        return file.read()


def _page_tasks(page: str) -> list[T.Task]:
    return [task for task in _loopback_tasks() if page in task.tags]


def _wanted_value(task: T.Task) -> int:
    found = re.search(r"[?&]want=(\d+)", _start_url(task) or "")
    assert found, task.id
    return int(found.group(1))


def _passes(name: str, arg: object, state: dict) -> bool:
    passed, _ = T.CHECKS[name](state, arg)
    return passed


def _is_visible_field(attrs: dict) -> bool:
    if attrs.get("type") == "hidden" or "hidden" in attrs:
        return False
    return attrs.get("aria-hidden") != "true"


def test_the_sight_task_file_has_at_least_twelve_tasks():
    assert len(_sight_tasks()) >= 12


def test_every_sight_task_id_is_unique():
    ids = [task.id for task in _sight_tasks()]

    assert len(set(ids)) == len(ids)


def test_every_sight_task_has_both_languages_and_the_sight_tag():
    for task in _sight_tasks():
        assert set(task.say) == {"es", "en"}, task.id
        assert task.say["es"].strip() and task.say["en"].strip(), task.id
        assert SIGHT_TAG in task.tags, task.id


def test_every_loopback_sight_task_carries_the_page_it_uses():
    for task in _loopback_tasks():
        pages = [tag for tag in task.tags if tag in PAGES]
        assert len(pages) == 1, f"{task.id}: {task.tags}"


def test_every_sight_task_starts_on_the_loopback_server_at_a_page_that_exists():
    for task in _loopback_tasks():
        url = _start_url(task)
        assert url and url.startswith(SERVE_PREFIX), task.id
        name = _page_name(url)
        assert "/" not in name and ".." not in name, f"{task.id}: {url!r}"
        assert os.path.exists(os.path.join(SIGHT_FOLDER, name)), f"{task.id}: {url!r}"


def test_every_loopback_sight_task_seed_comes_from_the_address():
    for task in _loopback_tasks():
        assert "?seed=" in _start_url(task), task.id


def test_every_sight_task_has_a_positive_limit_and_at_least_one_check():
    for task in _sight_tasks():
        assert task.max_seconds > 0, task.id
        assert task.expect, task.id


def test_every_sight_task_check_uses_a_known_check():
    for task in _sight_tasks():
        for name, _ in _checks(task.expect):
            assert name in T.CHECKS, f"{task.id}: {name}"


def test_every_sight_regex_compiles():
    for task in _sight_tasks():
        for name, arg in _checks(task.expect):
            if name in MATCH_CHECKS:
                re.compile(str(arg))


def test_every_sight_start_line_parses():
    for task in _sight_tasks():
        for line in task.start:
            assert parse_line(line) is not None, f"{task.id}: {line!r}"


def test_every_sight_page_is_one_html_file_with_a_canvas():
    for name in _page_files():
        page = _parse_page(name)
        assert "canvas" in page.tags, name
        assert page.tags[0] == "html", name


def test_no_sight_page_has_a_button_a_link_or_a_visible_field():
    for name in _page_files():
        page = _parse_page(name)
        assert "button" not in page.tags, name
        assert "a" not in page.tags, name
        assert not [attrs for attrs in page.fields if _is_visible_field(attrs)], name


def test_no_sight_page_loads_anything_from_outside():
    for name in _page_files():
        with open(os.path.join(SIGHT_FOLDER, name), encoding="utf-8") as file:
            body = file.read()
        assert "http://" not in body and "https://" not in body, name
        assert "@import" not in body, name
        assert _parse_page(name).sources == [], name


def test_every_sight_page_has_exactly_one_canvas():
    for name in _page_files():
        assert _parse_page(name).tags.count("canvas") == 1, name


def test_every_sight_page_reports_through_its_address_and_its_title():
    for name in _page_files():
        body = _page_body(name)
        assert "history.replaceState" in body, name
        assert "document.title" in body, name


def test_every_new_sight_page_draws_its_text_on_a_canvas_of_at_least_1000_by_600():
    for page in NEW_PAGES:
        body = _page_body(f"{page}.html")
        assert all(minimum in body for minimum in CANVAS_AT_LEAST), page
        assert "fillText" in body, page
        assert "requestAnimationFrame" in body, page


def test_every_new_sight_page_has_tasks_in_both_languages():
    for page in NEW_PAGES:
        tasks = _page_tasks(page)
        assert len(tasks) >= 2, page
        for task in tasks:
            assert task.say["es"].strip() and task.say["en"].strip(), task.id
            assert task.tags[:2] == (SIGHT_TAG, page), task.id


def test_every_loopback_sight_task_is_named_after_its_page():
    for task in _loopback_tasks():
        page = _page_name(_start_url(task)).removesuffix(".html")
        assert page in task.tags, task.id
        assert task.id.startswith(f"sight-{page}-"), task.id


def test_every_loopback_sight_task_checks_the_address():
    for task in _loopback_tasks():
        names = {name for name, _ in _checks(task.expect)}
        assert names & set(ADDRESS_CHECKS), task.id


def test_the_slider_tasks_accept_five_either_side_of_the_value_asked():
    for task in _page_tasks("slider"):
        want = _wanted_value(task)
        url = _start_url(task)
        highest = min(want + SLIDER_TOLERANCE, SLIDER_TOP)
        accepted = [f"{url}#value={value}" for value in range(want - SLIDER_TOLERANCE, highest + 1)]
        outside = (want - SLIDER_TOLERANCE - 1, want + SLIDER_TOLERANCE + 1)
        refused = [f"{url}#value={value}" for value in outside] + [url]
        patterns = [arg for name, arg in _checks(task.expect) if name == "url_matches"]
        assert patterns, task.id
        for pattern in patterns:
            assert all(_passes("url_matches", pattern, {"url": address}) for address in accepted), task.id
            assert not any(_passes("url_matches", pattern, {"url": address}) for address in refused), task.id


def test_the_slider_tasks_ask_for_a_drag():
    for task in _page_tasks("slider"):
        lines = {"done_lines": ["drag #4 300 320 720 320"]}
        presses = {"done_lines": ["press #4 300 320"]}
        actions = [arg for name, arg in _checks(task.expect) if name == "action_matches"]
        assert actions, task.id
        assert all(_passes("action_matches", arg, lines) for arg in actions), task.id
        assert not any(_passes("action_matches", arg, presses) for arg in actions), task.id


def test_the_doubleclick_tasks_open_with_an_open_line_and_select_with_a_press():
    opening = {"done_lines": ["open #2 400 260"]}
    pressing = {"done_lines": ["press #2 400 260"]}
    for task in _page_tasks("doubleclick"):
        opens = any("#opened=" in str(arg) for name, arg in _checks(task.expect) if name in ADDRESS_CHECKS)
        actions = [arg for name, arg in _checks(task.expect) if name == "action_matches"]
        assert actions, task.id
        assert all(_passes("action_matches", arg, opening) == opens for arg in actions), task.id
        assert all(_passes("action_matches", arg, pressing) != opens for arg in actions), task.id


def test_the_sight_readme_says_how_every_page_reports():
    with open(README_PATH, encoding="utf-8") as file:
        readme = file.read()

    for name in _page_files():
        assert f"`{name}`" in readme, name


def test_every_sight_page_is_used_by_a_loopback_task():
    used = {_page_name(_start_url(task)) for task in _loopback_tasks()}

    assert used == set(_page_files())


def test_the_sight_set_adds_two_public_canvas_tasks_on_excalidraw():
    canvas = _canvas_tasks()

    assert len(canvas) == 2
    for task in canvas:
        assert CANVAS_TAG in task.tags, task.id


def test_every_public_canvas_task_reads_the_surface_back():
    for task in _canvas_tasks():
        names = {name for name, _ in _checks(task.expect)}
        assert "seen_text" in names, task.id


def test_the_public_canvas_tasks_check_boxes_side_by_side_and_stacked():
    specs = [arg for task in _canvas_tasks() for name, arg in _checks(task.expect) if name == "seen_text"]

    assert any("right_of" in spec for spec in specs)
    assert any("below" in spec for spec in specs)


def test_the_sight_file_lists_without_running_anything(capsys):
    code = T.main(["--file", SIGHT_TASKS_PATH, "--list"])

    output = capsys.readouterr().out
    assert code == 0
    assert all(task.id in output for task in _sight_tasks())
