from __future__ import annotations

from benchmark.learning.schema import START, App, Control, Route, Step, Task

HOME = App("Lobby", {START: (Control("help", "button", "Help"),)})


def _named_in_a_sheet(app: str, button: str) -> App:
    """An app whose button opens a sheet that makes one thing with the name typed in it."""
    sheet = (Control("name", "textfield", "Name"), Control("ok", "button", "OK", opens=START, leaves="{name}"))

    return App(app, {START: (Control("new", "button", button, opens="sheet"), Control("share", "button", "Export")),
                     "sheet": sheet})


def _made(app: str) -> tuple[Step, ...]:
    return Step("open_app", text=app), Step("press", "new"), Step("type", "name", "{value}"), Step("press", "ok")


def _settings(*general: Control, look: tuple[Control, ...]) -> App:
    tabs = Control("general", "tab", "General", opens="general"), Control("look", "tab", "Apariencia", opens="look")

    return App("Panel", {START: tabs, "general": (*tabs, *general), "look": (*tabs, *look)})


DARK = Control("modo oscuro", "checkbox", "Modo oscuro", leaves="modo oscuro")
COMPACT = Control("modo compacto", "checkbox", "Modo compacto", leaves="modo compacto")
MINUTES, BEGIN = Control("minutes", "textfield", "Minutos"), Control("begin", "button", "Iniciar", leaves="{minutes}")
LAP = Control("lap", "button", "Vuelta")
CHATS = Control("Ana", "row", "Ana", opens="Ana"), Control("Luis", "row", "Luis", opens="Luis")
QUERY, SORT = Control("query", "textfield", "Search", leaves="found {query}"), Control("sort", "button", "Sort by date")

TIMING = Step("open_app", text="Pulso"), Step("type", "minutes", "{value}"), Step("press", "begin")
FINDING = Step("open_app", text="Crate"), Step("type", "query", "{value}"), Step("key", "query", "enter")
SENDING = (Step("open_app", text="Chatter"), Step("press", "Ana"), Step("type", "message", "{value}"),
           Step("press", "send"))
MAKING_TWO = *_made("Folio"), *_made("Agenda")


def _switching(tab: str) -> tuple[Step, ...]:
    return Step("open_app", text="Panel"), Step("press", tab), Step("press", "{value}")


def _chatter(*rows: Control, send: str = "Send") -> App:
    talk = Control("message", "textfield", "Message"), Control("send", "button", send, leaves="{message}")

    return App("Chatter", {START: rows, "Ana": talk, "Luis": talk})


FOLIO, AGENDA = _named_in_a_sheet("Folio", "New folder"), _named_in_a_sheet("Agenda", "New list")
RENAMED = _named_in_a_sheet("Folio", "Add folder")

TASKS = (
    Task("typed name", "en", "make a folder called {value} in Folio", "I need somewhere in Folio to keep {value}",
         ("Taxes", "Trips"), ("Folio: {value}",),
         Route((HOME, FOLIO), _made("Folio")), Route((HOME, RENAMED), _made("Folio")), {"Folio": "create folder"}),
    Task("two apps", "en", "make a folder in Folio and a list in Agenda called {value}",
         "set up {value} with a list in Agenda and a folder in Folio",
         ("Taxes", "Trips"), ("Folio: {value}", "Agenda: {value}"),
         Route((HOME, FOLIO, AGENDA), MAKING_TWO), Route((HOME, RENAMED, AGENDA), MAKING_TWO),
         {"Folio": "create folder", "Agenda": "create list"}),
    Task("switch", "es", "activá el {value} en Panel", "quiero ver Panel en {value}",
         ("modo oscuro", "modo compacto"), ("Panel: {value}",),
         Route((HOME, _settings(look=(DARK, COMPACT))), _switching("look")),
         Route((HOME, _settings(DARK, COMPACT, look=())), _switching("general")), {"Panel": "activar {value}"}),
    Task("number", "es", "poné un temporizador de {value} minutos en Pulso",
         "avisame con Pulso cuando pasen {value} minutos", ("10", "25"), ("Pulso: {value}",),
         Route((HOME, App("Pulso", {START: (MINUTES, BEGIN, LAP)})), TIMING),
         Route((HOME, App("Pulso", {START: (LAP, BEGIN, MINUTES)})), TIMING), {"Pulso": "poner temporizador"}),
    Task("search", "en", "search for {value} in Crate", "where in Crate did I leave {value}",
         ("invoices", "recipes"), ("Crate: found {value}",),
         Route((HOME, App("Crate", {START: (SORT, QUERY)})), FINDING),
         Route((HOME, App("Crate", {START: (QUERY, SORT)})), FINDING), {"Crate": "search files"}),
    Task("message", "en", "send {value} to Ana in Chatter", "tell Ana {value} on Chatter",
         ("hello", "thanks"), ("Chatter: {value}",),
         Route((HOME, _chatter(*CHATS)), SENDING), Route((HOME, _chatter(*CHATS, send="Send now")), SENDING),
         {"Chatter": "write to"}, {"row": "Ana"}),
)
