from runtime.fast import READY

NOTES = 'open_app "Notes"'


class Script:
    """An endpointer that follows a script, one event per chunk."""
    quiet_ms, speech_end_time = 0.0, None

    def __init__(self, events):
        self.it, self.in_speech = iter(events), False

    def feed(self, chunk):
        ev = next(self.it, None)
        self.in_speech = True if ev == "start" else False if ev == "end" else self.in_speech
        return ev

    def close(self):
        return "end"

    def reset(self):
        pass


class Speech:
    """A backend whose partials and final text are given."""
    def __init__(self, partials, final):
        self.partials, self.final = list(partials), final

    def stream(self):
        return self

    def feed(self, chunk):
        from transcription.base import Update
        text = self.partials.pop(0) if self.partials else None
        return [Update(time=1.0, text=text, lang="es", words=[("x", 0.99)])] if text else []

    def finish(self):
        from transcription.base import Update
        return Update(time=1.0, text=self.final, lang="es", words=[])


class Key:
    """An activation in hold mode whose key follows a script, one state per chunk."""
    mode, cancelled = "hold", False

    def __init__(self, states):
        self.states = iter(states)
        self.now = False

    @property
    def open(self):
        self.now = next(self.states, self.now)
        return self.now

    def text(self, text, lang):
        return text


class WakeWord:
    mode, open, cancelled = "wake", True, False

    def text(self, text, lang):
        return text[4:].strip() if text.lower().startswith("che") else None


OPEN = {"abrí notas": [(0, "open", READY, NOTES, "abrí notas")]}


class Sentences:
    """A backend whose streams hear, in turn, the given sentences; every decode is the whole sentence."""

    def __init__(self, *texts):
        self.texts, self.streams = list(texts), 0

    def stream(self):
        text = self.texts[self.streams] if self.streams < len(self.texts) else ""
        self.streams += 1
        return SaidStream(text)


class SaidStream:
    def __init__(self, text):
        self.text = text

    def feed(self, chunk):
        from transcription.base import Update
        return [Update(time=1.0, text=self.text, lang="es", words=[("x", 0.99)])]

    def finish(self):
        from transcription.base import Update
        return Update(time=1.0, text=self.text, lang="es", words=[])


def sentence(loud_chunks: int = 3, quiet_chunks: int = 7):
    """One sentence as audio: a few loud chunks, then the silence that ends it."""
    import numpy as np
    return [np.full(1280, 0.2, dtype=np.float32)] * loud_chunks + [np.zeros(1280, dtype=np.float32)] * quiet_chunks
