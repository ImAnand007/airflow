"""What is playing and the volume are the Mac's own keys, pressed by rule: no model, any app."""
import pytest

from runtime import keys
from runtime.fast import READY, Router


@pytest.mark.parametrize("code, text, lines", [
    ("es", "pausá el video", ("key playpause",)),
    ("es", "Pausá la música.", ("key playpause",)),
    ("es", "siguiente canción", ("key next",)),
    ("es", "subí el volumen", ("key volumeup", "key volumeup")),
    ("es", "bajale", ("key volumedown", "key volumedown")),
    ("es", "silenciá", ("key mute",)),
    ("es", "subí el volumen un poco", ("key volumeup", "key volumeup")),
    ("es", "subile un poco", ("key volumeup", "key volumeup")),
    ("es", "bajale un poco", ("key volumedown", "key volumedown")),
    ("es", "bajá el volumen un poco, por favor", ("key volumedown", "key volumedown")),
    ("es", "pasá a la siguiente canción", ("key next",)),
    ("es", "poné la próxima canción", ("key next",)),
    ("es", "pasá a la canción anterior", ("key previous",)),
    ("en", "pause the music", ("key playpause",)),
    ("en", "skip this song", ("key next",)),
    ("en", "turn up the volume", ("key volumeup", "key volumeup")),
    ("en", "mute", ("key mute",)),
])
def test_media_requests_are_rules(code, text, lines):
    steps = Router().parse(text, code, final=True)
    assert [(s.status, s.recipe) for s in steps] == [(READY, lines)]


@pytest.mark.parametrize("text", ["bajale un poco el brillo", "subí el volumen al máximo", "bajá un poco",
                                  "pasá a la siguiente pestaña", "pasá a la siguiente canción de la lista"])
def test_a_request_about_something_else_presses_no_media_key(text):
    steps = Router().parse(text, "es", final=True)

    assert all(not step.recipe for step in steps)


def test_a_media_key_is_posted_as_a_system_key_and_not_looked_up_as_a_letter(monkeypatch):
    pressed = []
    monkeypatch.setattr(keys, "media", lambda name: pressed.append(name))
    assert keys.press("playpause") is True and keys.press("Volume Up") is True
    assert pressed == ["playpause", "volumeup"]
    with pytest.raises(keys.KeyError_):
        keys.press("nosuchkey")


def test_a_link_that_leaves_the_site_is_marked_for_the_planner_and_same_site_links_are_not():
    from runtime.axtree import Element, _leaves
    assert _leaves("https://www.googleadservices.com/pagead/aclk?x=1", "youtube.com") == "googleadservices.com"
    assert _leaves("https://www.youtube.com/watch?v=abc", "youtube.com") == ""
    assert _leaves("https://music.youtube.com/watch?v=abc", "youtube.com") == ""
    assert _leaves("/watch?v=abc", "youtube.com") == "" and _leaves(None, "youtube.com") == ""
    ad = Element(id=4, role="AXLink", kind="link", label="Play now", leaves="tibia.com")
    assert ad.line(values=True) == '#4 link "Play now" -> tibia.com'
    assert ad.line() == '#4 link "Play now"'                  # the selector's own form is unchanged
