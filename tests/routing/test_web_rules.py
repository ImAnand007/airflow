import pytest

from runtime import apps, keys
from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, FAILED, Executor
from runtime.fast import READY, Router
from runtime.safety import DenyAll

YOUTUBE = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
PLAIN = "https://example.com/watch"
FIELD_KINDS = ("textfield", "searchfield", "textarea", "combobox")


def router():
    return Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)


def ready_player(text, code, site):
    """The player-control lines a request resolves to, only where the page in front has the key."""
    return [(s.status, s.line) for s in router().parse(text, code, final=True, site=site)
            if s.intent == "player" and s.status == READY]


@pytest.mark.parametrize("code, text, line", [
    ("es", "pausá el video", "key player.pause"),
    ("es", "dale play de nuevo al video", "key player.resume"),
    ("es", "activá el sonido del video", "key player.unmute"),
    ("es", "salí de pantalla completa", "key player.windowed"),
    ("es", "silenciá el video", "key player.mute"),
    ("es", "pantalla completa", "key player.fullscreen"),
    ("es", "adelantá", "key player.forward"),
    ("es", "retrocedé", "key player.backward"),
    ("es", "el siguiente", "key player.next"),
    ("es", "poné subtítulos", "key player.captions"),
    ("es", "desde el principio", "key player.restart"),
    ("es", "más rápido", "key player.faster"),
    ("es", "más lento", "key player.slower"),
    ("es", "modo cine", "key player.theater"),
    ("en", "pause the video", "key player.pause"),
    ("en", "resume the video", "key player.resume"),
    ("en", "unmute the video", "key player.unmute"),
    ("en", "exit full screen", "key player.windowed"),
    ("en", "mute the video", "key player.mute"),
    ("en", "full screen", "key player.fullscreen"),
    ("en", "skip forward", "key player.forward"),
    ("en", "rewind", "key player.backward"),
    ("en", "next video", "key player.next"),
    ("en", "turn on subtitles", "key player.captions"),
    ("en", "start over", "key player.restart"),
    ("en", "faster", "key player.faster"),
    ("en", "slower", "key player.slower"),
    ("en", "theater mode", "key player.theater"),
])
def test_every_control_is_a_rule_on_the_page_that_has_its_key(code, text, line):
    assert ready_player(text, code, YOUTUBE) == [(READY, line)]


@pytest.mark.parametrize("code, text", [
    ("es", "pantalla completa"), ("es", "el siguiente"), ("es", "poné subtítulos"),
    ("es", "desde el principio"), ("es", "más rápido"), ("es", "modo cine"),
    ("en", "full screen"), ("en", "next video"), ("en", "turn on subtitles"),
    ("en", "start over"), ("en", "faster"), ("en", "theater mode"),
])
@pytest.mark.parametrize("site", [None, PLAIN])
def test_a_control_is_not_a_rule_without_a_page_that_has_its_key(code, text, site):
    assert ready_player(text, code, site) == []


@pytest.mark.parametrize("code, text", [
    ("es", "subí el volumen"), ("es", "bajá el volumen"), ("es", "silenciá"),
    ("en", "volume up"), ("en", "volume down"), ("en", "mute"),
])
def test_the_macs_own_volume_and_mute_stay_its_keys_even_on_a_video_page(code, text):
    assert ready_player(text, code, YOUTUBE) == []


class FakeAX:
    def __init__(self, url):
        self.url = url

    def app_element(self, pid):
        return "app"

    def attr_raw(self, handle, name):
        return "win" if name == "AXFocusedWindow" else None

    def attr(self, handle, name):
        return self.url if name == "AXDocument" else None

    def attrs(self, handle, names):
        return {}


class FakeReader:
    def __init__(self, url):
        self.ax = FakeAX(url)

    def front(self):
        return {"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 1, "path": "/Applications/Safari.app"}

    def pump(self, seconds):
        pass


def snapshot(kind=None, bundle_id="com.apple.Safari"):
    elements = []
    if kind:
        elements.append(Element(id=1, role="AXTextField", kind=kind, label="Search", focused=True))
    return Snapshot(app={"name": "Safari", "bundle_id": bundle_id, "pid": 1}, elements=elements)


@pytest.fixture
def pressed(monkeypatch):
    calls = []
    monkeypatch.setattr(keys, "press", lambda combo, *args, **kw: calls.append(combo))
    monkeypatch.setattr(apps, "is_browser", lambda path: True)
    return calls


def test_the_pages_own_key_is_pressed_on_a_video_page(pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())

    r = ex.run(parse_line("key player.fullscreen"), snapshot(), "es")

    assert (r.status, pressed) == (DONE, ["f"])


@pytest.mark.parametrize("kind", FIELD_KINDS)
def test_a_focused_field_stops_the_page_key(kind, pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())

    r = ex.run(parse_line("key player.fullscreen"), snapshot(kind), "es")

    assert r.status == FAILED and pressed == []


def test_a_focused_field_leaves_pausing_to_the_macs_media_key(pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())

    r = ex.run(parse_line("key playpause"), snapshot("searchfield"), "es")

    assert (r.status, pressed) == (DONE, ["playpause"])


def test_pausing_a_video_still_presses_the_pages_own_key(pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())

    r = ex.run(parse_line("key playpause"), snapshot(), "es")

    assert (r.status, pressed) == (DONE, ["k"])


def test_pausing_with_a_native_app_in_front_is_the_macs_media_key(pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())
    ex.reader.front = lambda: {"name": "Music", "bundle_id": "com.apple.Music", "pid": 1,
                               "path": "/System/Applications/Music.app"}

    r = ex.run(parse_line("key playpause"), snapshot(bundle_id="com.apple.Music"), "es")

    assert (r.status, pressed) == (DONE, ["playpause"])


def test_a_page_without_the_key_does_not_get_a_page_key(pressed):
    ex = Executor(FakeReader(PLAIN), DenyAll())

    r = ex.run(parse_line("key player.fullscreen"), snapshot(), "es")

    assert (r.status, pressed) == (FAILED, [])


def test_a_plain_key_is_untouched_by_the_player_rule(pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())

    r = ex.run(parse_line("key cmd+l"), snapshot("textfield"), "es")

    assert (r.status, pressed) == (DONE, ["cmd+l"])


def player(*names):
    return Snapshot(app={"name": "Safari", "bundle_id": "com.apple.Safari", "pid": 1},
                    elements=[Element(id=i + 1, role="AXButton", kind="button", label=n) for i, n in enumerate(names)])


@pytest.mark.parametrize("line, buttons, key", [
    # the names are the ones YouTube's player showed in Chrome, in Spanish, on 17 Dec 2026
    ("key player.pause", ("Pausa (k)", "Silenciar (m)"), ["k"]),                       # playing: pause it
    ("key player.pause", ("Botón de reproducción (k)", "Silenciar (m)"), []),          # paused already
    ("key player.resume", ("Botón de reproducción (k)",), ["k"]),
    ("key player.resume", ("Pausa (k)",), []),
    ("key player.mute", ("Pausa (k)", "Silenciar (m)"), ["m"]),
    ("key player.mute", ("Pausa (k)", "Activar sonido (m)"), []),                      # a video the browser started muted
    ("key player.unmute", ("Activar sonido (m)",), ["m"]),
    ("key player.unmute", ("Silenciar (m)",), []),
    ("key player.fullscreen", ("Pantalla completa (f)",), ["f"]),
    ("key player.fullscreen", ("Salir del modo de pantalla completa (f)",), []),
    ("key player.windowed", ("Salir del modo de pantalla completa (f)",), ["f"]),
    ("key player.windowed", ("Pantalla completa (f)",), []),
    ("key player.pause", ("Pause (k)",), ["k"]),
    ("key player.pause", ("Play (k)",), []),
])
def test_a_control_that_asks_for_a_state_presses_the_key_only_when_the_player_is_not_in_it(line, buttons, key, pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())

    r = ex.run(parse_line(line), player(*buttons), "es")

    assert (r.status, pressed) == (DONE, key)


def test_a_player_whose_state_cannot_be_told_gets_the_key(pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())

    r = ex.run(parse_line("key player.pause"), player("Subtítulos (c)"), "es")

    assert (r.status, pressed) == (DONE, ["k"])


def test_play_or_pause_with_no_state_asked_stays_a_switch(pressed):
    ex = Executor(FakeReader(YOUTUBE), DenyAll())

    r = ex.run(parse_line("key playpause"), player("Botón de reproducción (k)"), "es")

    assert (r.status, pressed) == (DONE, ["k"])


@pytest.mark.parametrize("code, text, site, address", [
    ("es", 'buscá "OpenAI" en la web', "https://duckduckgo.com", "https://duckduckgo.com/?q=OpenAI"),
    ("en", "search the web for OpenAI", "https://duckduckgo.com", "https://duckduckgo.com/?q=OpenAI"),
    ("es", "buscá vuelos a Bariloche en internet", None, "https://www.google.com/search?q=vuelos+a+Bariloche"),
    ("en", "search online for cheap flights", None, "https://www.google.com/search?q=cheap+flights"),
    ("en", "search for web design courses", None, "https://www.google.com/search?q=web+design+courses"),   # the web inside what is asked stays
])
def test_the_web_named_as_the_place_to_search_is_not_searched_for(code, text, site, address):
    steps = router().parse(text, code, final=True, site=site)

    assert [(s.status, s.line) for s in steps] == [(READY, f'open_url "{address}"')]


@pytest.mark.parametrize("text", ["go back to the Wikipedia page", "go back to the GitHub site", "return to the search results page"])
def test_going_back_to_a_page_that_is_named_is_going_back(text):
    steps = router().parse(text, "en", final=True, site="https://example.com")

    assert [(s.status, s.recipe) for s in steps] == [(READY, ("back",))]


def test_a_phrase_that_only_looks_like_it_keeps_its_own_meaning():
    steps = router().parse("go back to the start", "en", final=True, site=YOUTUBE)

    assert [(s.status, s.line) for s in steps] == [(READY, "key player.restart")]
