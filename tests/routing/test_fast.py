import os

import pytest

from runtime import apps
from runtime import fast
from runtime.fast import BRAIN, READY, WAIT, Router


@pytest.fixture(autouse=True)
def fake_apps(monkeypatch):
    idx = {"safari": "/Applications/Safari.app", "notes": "/System/Applications/Notes.app",
           "notas": "/System/Applications/Notes.app", "notas de voz": "/System/Applications/VoiceMemos.app",
           "calendar": "/System/Applications/Calendar.app", "calendario": "/System/Applications/Calendar.app",
           "maps": "/System/Applications/Maps.app", "mapas": "/System/Applications/Maps.app",
           "music": "/System/Applications/Music.app",
           "system settings": "/System/Applications/System Settings.app",
           "ajustes del sistema": "/System/Applications/System Settings.app"}
    monkeypatch.setattr(apps, "index", lambda: idx)
    monkeypatch.setattr(apps, "resolve", lambda name, cutoff=0.72, prefix=True: None)
    monkeypatch.setattr(fast, "default_browser", lambda: "/Applications/Safari.app")


def st(text, code, **kw):
    return [(s.status, s.line) for s in Router().parse(text, code, **kw)]


def test_a_unique_app_name_fires_while_the_sentence_goes_on():
    assert st("abrí", "es") == [(WAIT, None)]
    assert st("abrí Saf", "es") == [(WAIT, None)]
    assert st("che, abrí Safari", "es") == [(READY, 'open_app "Safari"')]
    assert st("open maps", "en") == [(READY, 'open_app "Maps"')]


def test_a_name_that_could_get_longer_waits_for_a_close():
    assert st("abrime las notas", "es") == [(WAIT, None)]
    assert st("abrime las notas", "es", quiet_ms=160) == [(READY, 'open_app "Notes"')]
    assert st("abrime las notas de voz", "es") == [(READY, 'open_app "VoiceMemos"')]
    assert st("abrime las notas y", "es") == [(WAIT, None)]                 # a trailing "y" closes nothing
    assert st("abrime las notas y escribí", "es")[0] == (READY, 'open_app "Notes"')


def test_sites_search_and_what_is_left_to_the_brain():
    assert st("abrí Safari y andá a Wikipedia", "es") == [(READY, 'open_app "Safari"'), (READY, 'open_url "https://www.wikipedia.org"')]
    assert st("search for flights to Bariloche", "en") == [(WAIT, None)]
    assert st("search for flights to Bariloche", "en", final=True) == [
        (READY, 'open_url "https://www.google.com/search?q=flights+to+Bariloche"')]
    assert st("abrí el calendario y andá a hoy", "es", final=True) == [(READY, 'open_app "Calendar"'), (BRAIN, None)]
    assert st("open notes and type this is a note", "en", final=True) == [(READY, 'open_app "Notes"'), (BRAIN, None)]
    assert st("cerrá la ventana", "es", final=True) == [(BRAIN, None)]
    assert st("cerrá la ventana", "es", quiet_ms=400) == [(WAIT, None)]     # silence alone never gives up


def test_folders_and_a_clause_without_a_verb_joins_the_previous_one():
    home = os.path.expanduser("~")
    if os.path.isdir(home + "/Downloads"):
        assert st("abrí la carpeta de descargas", "es") == [(READY, f'open_path "{home}/Downloads"')]
        assert st("open the downloads folder", "en") == [(READY, f'open_path "{home}/Downloads"')]
    assert st("buscá vuelos y hoteles en Bariloche", "es", final=True) == [
        (READY, 'open_url "https://www.google.com/search?q=vuelos+y+hoteles+en+Bariloche"')]


def test_sentences_run_one_after_another_and_search_stays_in_the_open_site():
    assert st("Abrí Mercado Libre. Buscame una licuadora.", "es", final=True) == [
        (READY, 'open_url "https://www.mercadolibre.com.ar"'),
        (READY, 'open_url "https://listado.mercadolibre.com.ar/licuadora"')]
    # said on its own while that site is in front
    assert st("Buscame una licuadora.", "es", final=True, site="https://www.mercadolibre.com.ar/") == [
        (READY, 'open_url "https://listado.mercadolibre.com.ar/licuadora"')]
    # no site in front: a web search
    assert st("Buscame una licuadora.", "es", final=True) == [(READY, 'open_url "https://www.google.com/search?q=licuadora"')]
    # a verb inside the thing searched for does not start a new clause
    assert len(st("buscá cómo abrir un archivo zip", "es", final=True)) == 1
    # what the rules cannot do is left to the brain, in order
    assert st("Abrí YouTube, buscá Spinetta y poné el primero", "es", final=True) == [
        (READY, 'open_url "https://www.youtube.com"'),
        (READY, 'open_url "https://www.youtube.com/results?search_query=Spinetta"'), (BRAIN, None)]
    assert st("Open GitHub and search for llama.cpp", "en", final=True)[1] == (READY, 'open_url "https://github.com/search?q=llama.cpp"')


def test_polite_and_modal_requests_are_open_verbs():
    assert st("quiero abrir Safari", "es", final=True) == [(READY, 'open_app "Safari"')]
    assert st("quiero ver YouTube", "es", final=True) == [(READY, 'open_url "https://www.youtube.com"')]
    assert st("podés abrir Safari", "es", final=True) == [(READY, 'open_app "Safari"')]
    assert st("¿me abrís Safari?", "es", final=True) == [(READY, 'open_app "Safari"')]
    assert st("necesito ver el calendario", "es", final=True) == [(READY, 'open_app "Calendar"')]
    assert st("fijate en las notas", "es", final=True) == [(READY, 'open_app "Notes"')]
    assert st("can you open Notes", "en", final=True) == [(READY, 'open_app "Notes"')]
    assert st("could you open Safari", "en", final=True) == [(READY, 'open_app "Safari"')]
    assert st("I'd like to open Maps", "en", final=True) == [(READY, 'open_app "Maps"')]
    assert st("let's go to YouTube", "en", final=True) == [(READY, 'open_url "https://www.youtube.com"')]
    assert st("hey can you open Notes", "en", final=True) == [(READY, 'open_app "Notes"')]
    # a request that names nothing the closed set knows is still left to the screen
    assert st("quiero ir a la playa", "es", final=True) == [(BRAIN, None)]


def test_generic_head_nouns_and_multiword_fillers_are_dropped():
    assert st("abrime el safari por favor", "es", final=True) == [(READY, 'open_app "Safari"')]
    assert st("abrime la app de notas", "es", final=True) == [(READY, 'open_app "Notes"')]
    assert st("abrime la aplicación de notas", "es", final=True) == [(READY, 'open_app "Notes"')]
    assert st("abrime la página de YouTube", "es", final=True) == [(READY, 'open_url "https://www.youtube.com"')]
    assert st("abrime el sitio de YouTube", "es", final=True) == [(READY, 'open_url "https://www.youtube.com"')]
    assert st("open the notes app", "en", final=True) == [(READY, 'open_app "Notes"')]
    assert st("open the notes application", "en", final=True) == [(READY, 'open_app "Notes"')]
    assert st("start the music app", "en", final=True) == [(READY, 'open_app "Music"')]
    # "applications" is a folder name, not a generic head noun: the folder word still works
    applications = Router(is_folder=lambda path: path == "/Applications")
    assert [(s.status, s.line) for s in applications.parse("open the applications folder", "en", final=True)] == [
        (READY, 'open_path "/Applications"')]


def test_settings_aliases_a_browser_alias_and_a_spoken_domain():
    assert st("open settings", "en", final=True) == [(READY, 'open_app "System Settings"')]
    assert st("open system preferences", "en", final=True) == [(READY, 'open_app "System Settings"')]
    assert st("abrime los ajustes", "es", final=True) == [(READY, 'open_app "System Settings"')]
    assert st("abrime el navegador web", "es", final=True) == [(READY, 'open_app "Safari"')]
    assert st("abrime youtube punto com", "es", final=True) == [(READY, 'open_url "https://www.youtube.com"')]


def test_a_search_that_names_its_site_searches_there():
    youtube = 'open_url "https://www.youtube.com/results?search_query=Spinetta"'
    assert st("buscá en YouTube Spinetta", "es", final=True) == [(READY, youtube)]
    assert st("buscá Spinetta en YouTube", "es", final=True) == [(READY, youtube)]
    assert st("buscá en Mercado Libre una licuadora", "es", final=True) == [
        (READY, 'open_url "https://listado.mercadolibre.com.ar/licuadora"')]
    assert st("search YouTube for Spinetta", "en", final=True) == [(READY, youtube)]
    assert st("search for Spinetta on YouTube", "en", final=True) == [(READY, youtube)]
    assert st("look up Bariloche on Wikipedia", "en", final=True) == [
        (READY, 'open_url "https://es.wikipedia.org/w/index.php?search=Bariloche"')]
    assert st("search on GitHub for whisper", "en", final=True) == [
        (READY, 'open_url "https://github.com/search?q=whisper"')]
    # a query that only looks like a site name is not hijacked
    assert st("buscá el clima en Buenos Aires", "es", final=True) == [
        (READY, 'open_url "https://www.google.com/search?q=clima+en+Buenos+Aires"')]


def test_the_search_verbs_that_were_missing():
    assert st("averiguá el clima en Córdoba", "es", final=True) == [
        (READY, 'open_url "https://www.google.com/search?q=clima+en+C%C3%B3rdoba"')]
    assert st("consultá el pronóstico", "es", final=True) == [
        (READY, 'open_url "https://www.google.com/search?q=pron%C3%B3stico"')]
    assert st("find flights to Bariloche", "en", final=True) == [
        (READY, 'open_url "https://www.google.com/search?q=flights+to+Bariloche"')]
    assert st("look for flights to Bariloche", "en", final=True) == [
        (READY, 'open_url "https://www.google.com/search?q=flights+to+Bariloche"')]


def test_a_search_after_opening_the_browser_is_a_web_search():
    assert st("abrí el navegador y buscá vuelos a Bariloche", "es", final=True) == [
        (READY, 'open_app "Safari"'),
        (READY, 'open_url "https://www.google.com/search?q=vuelos+a+Bariloche"')]
    assert st("open the browser and search for flights to Bariloche", "en", final=True) == [
        (READY, 'open_app "Safari"'),
        (READY, 'open_url "https://www.google.com/search?q=flights+to+Bariloche"')]
    # a search after a non-browser app still belongs to the screen
    assert st("abrí mapas y buscame cafés cerca", "es", final=True) == [(READY, 'open_app "Maps"'), (BRAIN, None)]


def test_a_bare_boolean_word_in_yaml_keeps_its_ordinal():
    steps = Router().parse("open the first item on the list", "en", final=True)
    assert [(s.status, s.ordinal) for s in steps] == [(BRAIN, 1)]


def test_what_belongs_to_the_person_is_private():
    from runtime.fast import is_private
    for url in ("https://auth.afip.gob.ar/contribuyente_/login.xhtml", "https://www.arca.gob.ar", "https://www.galicia.ar/personas",
                "https://mail.google.com/mail/u/0/", "https://web.whatsapp.com", "https://www.mercadopago.com.ar/home"):
        assert is_private(url, "com.apple.Safari"), url
    for url in ("https://www.mercadolibre.com.ar", "https://www.youtube.com/results?search_query=x", "https://es.wikipedia.org"):
        assert not is_private(url, "com.apple.Safari"), url
    assert is_private(None, "com.apple.mail") and not is_private(None, "com.apple.calculator")


def test_a_verb_the_recogniser_left_one_letter_short_is_still_the_verb():
    from runtime.fast import _near
    assert _near("abr", "abri") and _near("habri", "abri") and _near("opens", "open") and _near("busco", "busca")
    assert not _near("ab", "abri") and not _near("abri", "abri") and not _near("casa", "abri") and not _near("y", "ir")
    assert not _near("how", "show") and not _near("pen", "open")          # a short word off by its first letter is another word
    r = Router()
    steps = r.parse("Abr el calendario y pon la vista de semana", "es", final=True)
    assert (steps[0].status, steps[0].line) == (READY, 'open_app "Calendar"')


def test_the_first_video_is_a_result_on_screen_not_a_site_that_sounds_like_it():
    r = Router()
    for text, code, n in (("abrí el primer video", "es", 1), ("abrí el segundo video", "es", 2), ("open the first video", "en", 1)):
        (step,) = r.parse(text, code, final=True)
        assert (step.status, step.line, step.ordinal) == ("brain", None, n), text
    (named,) = r.parse("abrí prime video", "es", final=True)
    assert named.line == 'open_url "https://www.primevideo.com"'        # said by its name, it is still the site


def test_asking_to_sign_in_or_create_an_account_is_a_task():
    r = Router()
    spanish = ("iniciá sesión en GitHub", "inicia sesión en GitHub", "iniciar sesión", "logueate",
               "loguearme", "entrá a mi cuenta", "creá una cuenta", "crear una cuenta", "registrate",
               "registrame")
    english = ("log in to GitHub", "log me in", "sign in", "sign me in", "create an account",
               "sign up", "sign me up", "register")

    for said in spanish:
        assert r.account_like(said, "es"), said
        assert r.is_task(r.parse(said, "es", final=True), said, "es"), said

    for said in english:
        assert r.account_like(said, "en"), said
        assert r.is_task(r.parse(said, "en", final=True), said, "en"), said


def test_a_sentence_that_only_names_a_site_stays_a_single_step():
    r = Router()

    steps = r.parse("abrí GitHub", "es", final=True)

    assert not r.account_like("abrí GitHub", "es")
    assert not r.is_task(steps, "abrí GitHub", "es")
    assert [(s.status, s.line) for s in steps] == [(READY, 'open_url "https://github.com"')]


def test_a_site_to_open_and_something_to_draw_there_is_an_address_and_a_task():
    router = Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)
    for code, said in (("es", "abrí excalidraw.com y dibujá un diagrama: un rectángulo que diga Voz"),
                       ("en", "open excalidraw.com and draw a diagram: a rectangle that says Voice")):
        steps = router.parse(said, code, final=True)

        assert steps[0].line == 'open_url "https://excalidraw.com"'
        assert len(steps) == 2 and steps[1].line is None
        assert router.is_task(steps, said, code)


def repeating(text, code):
    return [(s.line, s.repeat) for s in Router().parse(text, code, final=True)]


@pytest.mark.parametrize("text,code", [("scrolleá hasta que te diga basta", "es"), ("bajá sin parar", "es"),
                                       ("scroll down until I say stop", "en"), ("keep going down", "en")])
def test_a_scroll_said_until_told_to_stop_is_one_repeating_scroll_down(text, code):
    assert repeating(text, code) == [("scroll down", True)]


def test_a_bare_scroll_verb_without_an_until_phrase_scrolls_the_default_way_once():
    assert [s.line for s in Router().parse("scrolleá", "es", final=True)] == ["scroll down"]
    assert repeating("scrolleá", "es") == [("scroll down", False)]


def test_only_the_clause_said_with_the_until_phrase_repeats():
    assert repeating("abrí notas y bajá sin parar", "es") == [('open_app "Notes"', False), ("scroll down", True)]


def test_the_until_phrase_is_removed_from_the_clause_it_repeats():
    assert [s.text for s in Router().parse("subí hasta que te avise", "es", final=True)] == ["subí"]


def test_a_volume_key_said_until_told_to_stop_repeats_the_key_once_per_run():
    assert repeating("subí el volumen hasta que te diga", "es") == [("key volumeup", True)]


@pytest.mark.parametrize("text", ["abrí notas hasta que te diga", "escribí hola sin parar",
                                  "scrolleá a la derecha sin parar"])
def test_a_clause_that_cannot_repeat_keeps_the_phrase_and_goes_the_usual_way(text):
    steps = Router().parse(text, "es", final=True)

    assert [s.repeat for s in steps] == [False] * len(steps)
    assert " ".join(s.text for s in steps) == text


def test_a_bare_scroll_word_with_its_way_repeats_that_way_and_alone_stays_as_it_was():
    router = Router()

    assert [(s.line, s.repeat) for s in router.parse("scrolleá hacia abajo hasta que te diga basta", "es")] == [("scroll down", True)]
    assert [(s.line, s.repeat) for s in router.parse("scrolleá para arriba sin parar", "es")] == [("scroll up", True)]
    assert [s.repeat for s in router.parse("scrolleá hacia abajo", "es")] == [False]
