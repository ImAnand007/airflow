import pytest

from runtime.fast import Router
from transcription.langid import detect


def _search(phrase: str) -> list[str | None]:
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None,
                    is_folder=lambda path: False)
    return [step.line for step in router.parse(phrase, detect(phrase, default="en"), final=True)]


@pytest.mark.parametrize("phrase", [
    "Търси Atlas в интернет", "Vyhledej na webu Atlas", "Søg på nettet efter Atlas",
    "Suche im Web nach Atlas", "Κάνε αναζήτηση για το Atlas", "Otsi veebist Atlas",
    "Hae netistä Atlas", "Cherche Atlas sur le web", "Pretraži web za Atlas",
    "Cerca Atlas sul web", "Ieškok Atlas internete", "Sameklē Atlas internetā",
    "Fittex fuq l-internet għal Atlas", "Zoek even op Atlas", "Wyszukaj w sieci Atlas",
    "Pesquisa o Atlas na web", "Caută pe internet Atlas", "Найди в интернете Atlas",
    "Nájdi Atlas na webe", "Poišči Atlas na spletu", "Знайди в інтернеті Atlas",
    "Keress rá az interneten Atlas", "Sök på nätet efter Atlas",
])
def test_only_the_requested_subject_reaches_web_search(phrase: str) -> None:
    assert _search(phrase) == ['open_url "https://www.google.com/search?q=Atlas"']


@pytest.mark.parametrize(("phrase", "query"), [
    ('search "Atlas online"', "Atlas+online"),
    ('search "online Atlas"', "online+Atlas"),
    ('suche „Atlas im Web“', "Atlas+im+Web"),
    ('cherche «Atlas sur le web»', "Atlas+sur+le+web"),
    ('search the web for "Atlas online"', "Atlas+online"),
    ("search Atlas online courses", "Atlas+online+courses"),
    ("search online", "online"),
])
def test_keep_web_words_in_the_subject(phrase: str, query: str) -> None:
    assert _search(phrase) == [f'open_url "https://www.google.com/search?q={query}"']


@pytest.mark.parametrize("command", ["Fittex Atlas fuq il-web", "Sök på webben efter Atlas"])
def test_web_phrases_apply_to_additional_spellings(command: str) -> None:
    assert _search(command) == ['open_url "https://www.google.com/search?q=Atlas"']


@pytest.mark.parametrize("command", ["Apri l'app Atlas", "Άνοιξε την εφαρμογή Atlas", "Just open Atlas"])
def test_qualified_application_requests_keep_the_installed_name(command: str) -> None:
    router = Router(apps_index=lambda: {"atlas": "/Atlas.app"}, apps_resolve=lambda *args, **kwargs: None,
                    is_folder=lambda path: False)
    steps = router.parse(command, detect(command, default="en"), final=True)

    assert [step.line for step in steps] == ['open_app "Atlas"']
