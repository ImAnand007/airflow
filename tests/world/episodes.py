from __future__ import annotations

from dataclasses import replace

from runtime.actions import parse_line
from runtime.world.schema import Episode, Performed

FINDER = ("com.apple.finder", "Finder")
NOTES = ("com.apple.Notes", "Notes")
SAFARI = ("com.apple.Safari", "Safari")
REMINDERS = ("com.apple.reminders", "Reminders")
PLAYER = ("com.example.player", "Player")
TERMINAL = ("com.apple.Terminal", "Terminal")


def step(line: str, app: tuple[str, str] = FINDER, *appeared: str, state: str = "") -> Performed:
    return Performed(replace(parse_line(line), raw=""), *app, appeared, state)


def episode(request: str, *steps: Performed | None, lang: str = "en", ran: tuple[str, ...] = (),
            private: tuple[str, ...] = (), values: tuple[str, ...] = ()) -> Episode:
    return Episode(request, lang, steps, tuple(parse_line(line) for line in ran), private, values=values)


def folder(name: str, request: str = "", lang: str = "en") -> Episode:
    return episode(request or f"create a folder named {name}", step("key cmd+shift+n", FINDER, 'textfield "Name"'),
                   step(f'type textfield "Name" "{name}"'),
                   step('key enter on textfield "Name"', FINDER, f'row "{name}"', 'row "Holidays"', 'button "Share"'),
                   lang=lang)


def note(request: str, title: str, body: str) -> Episode:
    return episode(request, step("key cmd+n", NOTES), step(f'type textfield "Title" "{title}"', NOTES),
                   step(f'type textarea "Body" "{body}"', NOTES, 'button "Done"'))


def search(request: str, address: str, lang: str = "en") -> Episode:
    return episode(request, step('open_app "Safari"', SAFARI), step("key cmd+l", SAFARI),
                   step(f'type textfield "Address" "{address}"', SAFARI),
                   step('key enter on textfield "Address"', SAFARI, 'button "Reload"', f'link "{address} - Wiki"'),
                   lang=lang)


def lines(steps) -> list[str]:
    return [action.line() for action in steps]
