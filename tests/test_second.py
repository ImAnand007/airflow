"""A sentence the first model did not make sense of is heard again by a per-language one."""
from types import SimpleNamespace

from runtime import capacity
from transcription.second import SecondOpinion


class Model:
    def __init__(self, text):
        self.text, self.fed = text, 0

    def stream(self):
        return self

    def feed(self, chunk):
        self.fed += 1
        return []

    def finish(self):
        return SimpleNamespace(text=self.text)


VERBS = ("abri", "anda", "open")
understood = lambda text, lang: text.lower().split()[0].strip("¡!.,") in VERBS if text.split() else False


def test_a_sentence_that_was_understood_is_not_heard_twice():
    loaded = []
    s = SecondOpinion(understood, ["es"], load=lambda code: loaded.append(code) or Model("x"))
    assert s.better([b"a"], "abri notas", "es") is None and loaded == []


def test_the_users_language_is_tried_and_its_transcript_used_when_it_makes_sense():
    models = {"es": Model("Anda a GitHub!"), "en": Model("and a get hub")}
    s = SecondOpinion(understood, ["es", "en"], load=lambda code: models[code])
    assert s.better([b"a", b"b"], "Анда гидхап.", "en") == ("Anda a GitHub!", "es")
    assert models["es"].fed == 2 and models["en"].fed == 0          # the first language that understands it wins


def test_nothing_better_means_the_first_transcript_stays():
    s = SecondOpinion(understood, ["es"], load=lambda code: Model("Reproducimos IVA."))
    assert s.better([b"a"], "Reproducí música.", "es") is None
    assert SecondOpinion(understood, ["es"], load=lambda code: 1 / 0).better([b"a"], "nada", "es") is None   # a missing model


def test_a_third_and_stronger_model_is_asked_only_when_the_small_ones_did_not_help():
    asked = []
    last = lambda chunks, lang: asked.append(lang) or "Abri Safari."
    s = SecondOpinion(understood, ["es", "en"], load=lambda code: Model("Arisa Fari."), last=last)
    assert s.better([b"a"], "Aurisa Fari.", "es") == ("Abri Safari.", "es") and asked == ["es"]
    asked.clear()
    assert SecondOpinion(understood, ["es"], load=lambda code: Model("Anda a GitHub"), last=last).better([b"a"], "x", "es") == ("Anda a GitHub", "es")
    assert asked == []                                           # the small model was enough


def test_whisper_is_given_the_audio_and_the_language_and_short_noise_is_not_sent():
    import numpy as np
    from transcription import whisper
    seen = {}
    def run(audio, **kw):
        seen.update(n=len(audio), **kw)
        return {"text": " Abrí Safari. "}
    chunks = [np.zeros(8000, dtype=np.float32), np.zeros(8000, dtype=np.float32)]
    assert whisper.transcribe(chunks, "es", run=run) == "Abrí Safari." and seen["n"] == 16000 and seen["language"] == "es"
    assert whisper.transcribe([np.zeros(500, dtype=np.float32)], "es", run=run) == ""


def test_one_model_for_the_whole_sentence_is_the_only_second_hearing():
    asked = []

    def whole(chunks, code):
        asked.append(code)
        return {"es": "Anda a YouTube.", "en": "How do you make you two?"}[code]

    loaded = []
    s = SecondOpinion(understood, ["en", "es"], load=lambda code: loaded.append(code), last=lambda c, l: 1 / 0, whole=whole)
    assert s.better([b"a"], "nada", "es") == ("Anda a YouTube.", "es")
    assert asked == ["en", "es"] and loaded == []          # no per-language model, no last resort


def test_a_whole_sentence_model_that_fails_loses_nothing():
    s = SecondOpinion(understood, ["es"], whole=lambda chunks, code: 1 / 0)
    assert s.better([b"a"], "nada", "es") is None


def test_the_configured_second_hearing_is_built_from_the_settings():
    from transcription import second

    cohere = second.from_config(
        understood,
        torch_installed=True,
        policy=capacity.Settings(),
        configuration={"second_hearing": {"engine": "cohere", "model": "m"}},
    )
    assert cohere._whole is not None and cohere._last is None

    per_language = second.from_config(
        understood,
        torch_installed=True,
        policy=capacity.Settings(),
        configuration={"second_hearing": {"engine": "per_language"}},
    )
    assert per_language._whole is None and per_language._last is not None


def test_a_runtime_without_torch_hears_the_sentence_with_one_model():
    from transcription import second

    configuration = {"second_hearing": {"engine": "per_language", "no_torch": {"model": "m"}}}

    stripped = second.from_config(understood, torch_installed=False,
                                  policy=capacity.Settings(), configuration=configuration)
    assert stripped._whole is not None and stripped._last is None

    full = second.from_config(understood, torch_installed=True,
                              policy=capacity.Settings(), configuration=configuration)
    assert full._whole is None and full._last is not None


def _cannot_hear(chunks, code):
    raise RuntimeError("no mlx_audio")


def test_a_configured_model_that_cannot_load_is_reported_once(capsys):
    from transcription import second
    second._REPORTED.clear()
    opinion = SecondOpinion(understood, ["es"], whole=_cannot_hear)

    assert opinion.better([b"a"], "nada", "es") is None
    assert opinion.better([b"a"], "nada", "es") is None

    said = capsys.readouterr().err
    assert said.count("whole-sentence model") == 1 and "RuntimeError" in said
    assert "no mlx_audio" not in said


def test_the_whole_sentence_listener_loads_its_model_once_and_skips_silence():
    import numpy as np
    from types import SimpleNamespace

    from transcription.cohere import whole_sentence
    made = []

    class Fake:
        def transcribe(self, audio, lang):
            return SimpleNamespace(text=f" {lang}:{audio.size} ")

    listen = whole_sentence("m", make=lambda name: made.append(name) or Fake())
    assert listen([np.zeros(100, dtype=np.float32)], "es") == ""           # under a tenth of a second
    assert listen([np.zeros(8000, dtype=np.float32), np.zeros(8000, dtype=np.float32)], "es") == "es:16000"
    assert listen([np.zeros(16000, dtype=np.float32)], "en") == "en:16000"
    assert made == ["m"]
