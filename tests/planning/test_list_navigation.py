import pytest

from runtime.lang import available
from runtime.progress.goals import Outcome, parse_goal
from runtime.snapshot import Snapshot
from transcription.langid import detect


@pytest.mark.parametrize(("code", "request_text"), [
    ("en", "Scroll to the bottom of the list"),
    ("es", "Bajá al final de la lista"),
    ("bg", "Превърти надолу до края на списъка"),
    ("cs", "Posuň se dolů na konec seznamu"),
    ("da", "Rul ned til slutningen af listen"),
    ("de", "Scrolle nach unten bis zum Ende der Liste"),
    ("el", "Κύλισε κάτω ως το τέλος της λίστας"),
    ("et", "Keri alla nimekirja lõpuni"),
    ("fi", "Vieritä alas listan loppuun"),
    ("fr", "Descends tout en bas de la liste"),
    ("hr", "Listaj dolje do kraja popisa"),
    ("hu", "Görgess le a lista végéig"),
    ("it", "Vai giù fino alla fine della lista"),
    ("lt", "Slinkite žemyn iki sąrašo pabaigos"),
    ("lv", "Ritini lejup līdz saraksta galam"),
    ("mt", "Inżel ’l isfel sal-aħħar tal-lista"),
    ("nl", "Scroll omlaag tot onderaan de lijst"),
    ("pl", "Przewiń w dół do końca listy"),
    ("pt", "Role para baixo até o final da lista"),
    ("ro", "Derulează în jos până la finalul listei"),
    ("ru", "Пролистай вниз до конца списка"),
    ("sk", "Posuň sa nadol na koniec zoznamu"),
    ("sl", "Pomakni se dol do konca seznama"),
    ("sv", "Skrolla ner till slutet av listan"),
    ("uk", "Прокрути вниз до кінця списку"),
])
def test_short_navigation_needs_a_complete_request_and_observed_traversal(code: str, request_text: str) -> None:
    assert detect(request_text, default="en") == code
    goal = parse_goal(request_text + ".", code)
    assert goal and goal.ends_at_list_end
    assert goal.inspect(Snapshot({}, texts=["Atlas"])) != Outcome.REACHED
    assert parse_goal(f'Alpha "{request_text}"', code) is None
    assert parse_goal("Alpha " + request_text, code) is None
    assert parse_goal(request_text + " Alpha", code) is None
    other_languages = [other for other in available() if other != code]
    assert detect(request_text, other_languages, default=other_languages[0]) != code


@pytest.mark.parametrize("payload", [
    "Search for scroll to the end of the list", "Type scroll to the end of the list",
    "Do not go to the bottom of the list", "No bajes al final de la lista",
    "Find the end of the list", "Delete down to the end of the list",
])
def test_a_destination_alone_cannot_start_traversal(payload: str) -> None:
    assert parse_goal(payload, detect(payload, default="en")) is None
