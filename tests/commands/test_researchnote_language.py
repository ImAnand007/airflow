import pytest

from runtime.researchnote import matches_request


@pytest.mark.parametrize(
    "text, code",
    [
        ("buscá en internet los horarios de los trenes y anotalos en Notes", "es"),
        ("buscá en la web cuánto sale un pasaje y anotalo en estas notas", "es"),
        ("busquemos una receta de una pizza y la escribamos en estas notas", "es"),
        ("buscá una receta de pizza y escribila en esta nota", "es"),
        ("buscar en internet la receta de pan y escribirla en Notes", "es"),
        ("buscar en la web los precios de las frutas y pasarlos a estas notas", "es"),
        ("en estas notas anotá los precios que busques en internet", "es"),
        ("en Notes escribí lo que encuentres buscando en la web sobre café", "es"),
        ("busquen en internet los museos de la ciudad y anótenlos en Notes", "es"),
        ("look up the best time to plant tomatoes and put it in this note", "en"),
        ("search the web for train schedules and write them to Notes", "en"),
        ("find museum opening hours online and add them to my notes", "en"),
        ("in Notes, save a summary from a web search about solar panels", "en"),
        ("put in this note what you find when you search the internet for tea", "en"),
    ],
)
def test_matches_research_and_note_requests(text: str, code: str) -> None:
    assert matches_request(text, code)


@pytest.mark.parametrize(
    "text, code",
    [
        ("buscá en Notes dónde anoté la receta", "es"),
        ("search the web for bread and write the result in notes.md", "en"),
        ("buscá una receta y escribila en notas.txt", "es"),
        ("search in Notes for my grocery list", "en"),
        ("buscá la nota de la receta dentro de Notes", "es"),
        ("dictá en Notes: llamar al plomero", "es"),
        ('type "meeting at noon" in this note', "en"),
        ("escribí literalmente esto en Notes: comprar pan", "es"),
        ("buscá en internet un regalo y envialo desde Notes", "es"),
        ("buscá en internet un producto y pagalo desde Notes", "es"),
        ("look up a recipe online, put it in Notes, and delete the old note", "en"),
        ("search the web for train times and send them from my notes to a friend", "en"),
        ("how do I search the web and put the result in Notes?", "en"),
        ("cómo hago para buscar en internet y anotarlo en estas notas", "es"),
        ("what is the best way to look something up online and save it to Notes", "en"),
        ("search the web for a recipe and put it in Notes, then play some music", "en"),
        ("buscá en internet el clima y anotalo en Notes y decime un chiste", "es"),
        ("buscá en internet un libro y anotalo en Notes y abrí la calculadora", "es"),
        ("look up tea online and add it to Notes and call my neighbor", "en"),
    ],
)
def test_rejects_requests_that_are_not_web_research_into_notes(text: str, code: str) -> None:
    assert not matches_request(text, code)
