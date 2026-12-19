from __future__ import annotations

import functools
import threading
from concurrent.futures import Future
from contextlib import nullcontext
from typing import TYPE_CHECKING

from .hush import StopListener
from .measurement.local import SpeechTiming
from . import screenwords

if TYPE_CHECKING:
    from collections.abc import Callable
    from .axtree import Snapshot
    from .live import LiveCommand, LiveReport

def _level_meter(factory):
    """The meter's floor and ceiling from data/stt.yaml, or the measured defaults."""
    try:
        from transcription import config
        section = config().get("level") or {}
        return factory(float(section.get("floor", 0.004)), float(section.get("ceiling", 0.2)))
    except (OSError, TypeError, ValueError):
        return factory()


def _prefer_screen_words(stream, snapshot: Snapshot | None, limits: screenwords.ScreenWordLimits) -> None:
    """Hand the labels of the window in front to the speech model, for this utterance only.
    Backends that cannot favour words have no `prefer`."""
    prefer = getattr(stream, "prefer", None)
    if prefer is None or snapshot is None:
        return

    prefer(screenwords.screen_words(snapshot, limits))


def _finish_into(finished: Future, finish: Callable[[], LiveReport]) -> None:
    """Run a command's finish on a thread of its own, keeping its report, or what it raised, for
    the listening thread, which goes on reading the audio meanwhile."""
    try:
        finished.set_result(finish())
    except BaseException as error:  # noqa: BLE001  raised again on the listening thread, as if finish had run there
        finished.set_exception(error)


def listen(source, backend, live: LiveCommand, default_lang: str, on_partial=None, once: bool = False, activation=None,
           second=None, should_stop=None, endpointer_factory: Callable[[], object] | None = None):
    """Yield a LiveReport per utterance heard on `source` that was meant for the agent. Every
    utterance that was acted on is finished, even when its last decode came back empty or failed;
    one closed or interrupted before then cancels and drains what it had started.

    activation (runtime.activation.Activation) says what "meant for the agent" is:
    - hold: the audio between the key going down and coming up is the command. The release ends
      it at once, with no wait for silence; a pause while the key is held does not.
    - wake: every sentence is transcribed, and only one that starts with the wake phrase is a
      command (the phrase is removed). Until the phrase is heard nothing is shown or prepared.
    - always, or None: every sentence is a command.

    second (stt.second.SecondOpinion): when an accepted command was not acted on and the rules
    find no verb they know in its final transcript, its audio is heard again by a per-language model.

    While a command is carried out the source is still read. What is read then is kept and heard
    once the command ends, in order, as if it had been read then; but while the command is in a
    long phase (live.long_running) it is only heard for a spoken stop, and then dropped.

    endpointer_factory makes the utterance endpointer; tests pass a scripted one, the real
    Endpointer is the default."""
    from .audio import SR, Endpointer, LevelMeter, stream_origin
    from .holdbuffer import HoldBuffer
    from collections import deque
    hold = activation is not None and activation.mode == "hold"
    meant = (lambda text, lang: activation.text(text, lang)) if activation is not None else (lambda text, lang: text)
    ep = (endpointer_factory or Endpointer)()
    meter = _level_meter(LevelMeter)
    measurement = getattr(live, "measurement", None)
    decoding = nullcontext()
    stream = None
    last = None
    accepted = False                      # this utterance is for the agent: the command has been started
    active = False                        # an utterance is open (a key was pressed, or speech began)
    voiced = None                         # when the last voiced chunk of this utterance arrived
    pre: deque = deque(maxlen=4)          # audio just before speech was detected: the first sounds of the command
    audio: list = []
    last_raw_text, last_raw_lang = "", default_lang   # last non-empty decode, in case the final one is blank
    stream_error = ""
    screen_limits = screenwords.configured_limits()
    held = HoldBuffer(source, hold, lambda: activation.open)

    def finish_while_listening(command: str, lang: str, t_end):
        """live.finish on a thread of its own, while this thread goes on reading the source: what is
        read is kept for after the command, or heard for a stop in a long phase. start() and
        update() are only called from the loop below, never while this runs."""
        finished: Future = Future()
        threading.Thread(target=_finish_into, args=(finished, functools.partial(live.finish, command, lang, t_end)),
                         name="command", daemon=True).start()
        stop_listener = StopListener(backend, live.long_running, live.ex.stop)
        while not finished.done():
            if not held.read_during_command(stop_listener, live.ex.stop):
                break
        return finished.result()

    def accept() -> None:
        nonlocal active
        if should_stop is not None and should_stop():
            return                        # the service is stopping: a new utterance must not clear its stop
        active = True
        live.start()
        live.ex.stop.clear()
        live.speech_started()
        if stream is not None:
            _prefer_screen_words(stream, live.pre_snap, screen_limits)

    def close_utterance(error: str = "", finish=None, is_abandoned: bool = False):
        """Finish the open utterance with what was heard, or cancel and drain it when there was no
        command. Returns its report, if any, and always leaves no job running for the next one.
        finish: how the command is finished; is_abandoned cancels without carrying out a command."""
        nonlocal stream, last, accepted, active, pressed, last_raw_text, last_raw_lang
        if stream is None and not accepted and not active:
            return None
        report = None
        current_stream, stream = stream, None
        if current_stream is not None and hold:
            ep.reset()
            pressed = False
        try:
            if is_abandoned:
                if accepted or active:
                    accepted, active = False, False
                    live.cancel()
                if error:
                    live.notify("error", message=error)
                return None
            text, lang, u = "", "", None
            if current_stream is not None:
                try:
                    with decoding:
                        u = current_stream.finish()
                except Exception as exc:  # noqa: BLE001  a failed final decode still ends the utterance
                    error = error or f"{type(exc).__name__}: {exc}"
                if u is not None:
                    live.pointing.hear(u)
                    text, lang = (getattr(u, "text", "") or "").strip(), (getattr(u, "lang", "") or "")
            if not text and (live.fired or live.submitted) and last_raw_text:
                # Acted on a partial: the command still has to be closed with the words that started it.
                text, lang = last_raw_text, last_raw_lang
            lang = lang or default_lang
            typing = hold and activation.cancelled and not live.fired   # a shortcut, not a request
            command = meant(text, lang) if text else None
            if command is not None and not accepted and not typing:
                accepted = True
                accept()
            if second is not None and accepted and command and not typing and not live.fired:
                better = second.better(audio, text, lang)
                if better is not None:
                    text, lang = better
                    command = meant(text, lang) if text else None
            if accepted and command and not typing:
                if measurement is not None and isinstance(decoding, SpeechTiming):
                    measurement.model(decoding.event(sum(map(len, audio)) / SR, bool(error)))
                try:
                    report = (finish or live.finish)(command, lang, voiced or ep.speech_end_time)
                except Exception as exc:  # noqa: BLE001  finish must not leave the worker or inputs behind
                    error = error or f"{type(exc).__name__}: {exc}"
                    accepted, active = False, False
                    live.cancel()
                if report is not None and error:
                    report.error = report.error or error
            elif accepted:
                accepted, active = False, False
                live.cancel()
            if error:
                live.notify("error", message=error)
            return report
        except BaseException:
            if accepted or active:
                live.cancel()
            raise
        finally:
            accepted, active, last = False, False, None
            last_raw_text, last_raw_lang = "", default_lang
            live.pointing.end()

    pressed = False                       # hold mode: the key is down and the command has been prepared
    current_epoch: int | None = None

    try:
        for item in held.heard_in_order():
            while True:
                captured_at, chunk, is_open, epoch = item
                if not hold or epoch is None or epoch == current_epoch:
                    break
                current_epoch = epoch
                pre.clear()
                if stream is not None:
                    report = close_utterance(stream_error, finish_while_listening)
                    stream_error = ""
                    if report is not None:
                        yield report
                    if once:
                        return
                    continue
                if active:
                    active, pressed = False, False
                    live.cancel()
                elif pressed:
                    pressed = False
                    live.notify("state", value="idle")
                break
            ev = ep.feed(chunk)
            if active or pressed:
                live.notify("level", value=meter.level(chunk))
            if hold:
                # The key says whose the sentence is and when it ends; the sound detector only says
                # when the first sound comes (silence is not sent to the speech model, which makes up
                # words for it) and measures the pauses.
                if is_open and not pressed:
                    pressed = True
                    accept()                      # read the screen while the user draws breath
                elif not is_open and pressed and stream is None:
                    pressed = False               # pressed and let go without a word
                    if active:
                        live.cancel()
                        active = False
                    else:
                        live.notify("state", value="idle")
                if stream is None:
                    ev = "start" if is_open and (ev == "start" or getattr(ep, "in_speech", False)) else None
                else:
                    ev = None if is_open else "end"
            elif stream is not None and ev == "start":
                ev = None
            if stream is None and ev != "start":
                pre.append(chunk)
                continue
            if ev == "start":
                stream, last, voiced = backend.stream(), None, None
                if measurement is not None:
                    decoding = SpeechTiming(getattr(backend, "name", ""))
                # The pointer is read from the first sound of a sentence until the sentence is
                # closed, never at any other time, and close_utterance forgets all of it. Its words
                # are placed from when the stream's first audio was captured: this thread can be
                # behind the microphone, and the chunks wait in its queue meanwhile.
                live.pointing.begin(stream_origin(captured_at, [*pre, chunk]))
                stream_error, last_raw_text, last_raw_lang = "", "", default_lang
                audio = list(pre)                     # this sentence's audio, kept until it ends, for a second hearing
                accepted = hold or activation is None or activation.mode != "wake"
                if accepted and not hold:
                    accept()
                if hold:
                    _prefer_screen_words(stream, live.pre_snap, screen_limits)   # the screen was read when the key went down
                with decoding:
                    for old in pre:
                        stream.feed(old)
                pre.clear()
            voiced = ep.speech_end_time or voiced
            audio.append(chunk)
            fresh = False
            try:
                with decoding:
                    updates = stream.feed(chunk)
            except Exception as exc:  # noqa: BLE001  a broken decode ends the utterance instead of the listener
                stream_error = f"{type(exc).__name__}: {exc}"
                updates, ev = (), "end"
            for u in updates:
                last, fresh = u, True
            if fresh:
                live.pointing.hear(last)
            if last is not None and ev != "end":
                lang = last.lang or default_lang
                text = meant(last.text, lang)
                if (last.text or "").strip():
                    last_raw_text, last_raw_lang = last.text.strip(), lang
                if text is not None and not accepted:
                    accepted = True               # the wake phrase was heard: from here on it is a command
                    accept()
                if accepted:
                    if fresh and on_partial:
                        on_partial(last)
                    live.update(text or "", lang, ep.quiet_ms, last.words[-1][1] if last.words else 1.0, fresh)
                    if not hold and live.should_close(text or "", lang, ep.quiet_ms):
                        ev = ep.close()
            if ev == "end":
                report = close_utterance(stream_error, finish_while_listening)
                stream_error = ""
                if report is not None:
                    yield report
                if once:
                    return
    except GeneratorExit:
        close_utterance("the listener was closed mid-utterance", is_abandoned=True)
        raise
    except BaseException:
        close_utterance("the audio source failed mid-utterance", is_abandoned=True)
        raise
    else:
        if stream is not None or accepted or active:
            report = close_utterance("the audio source ended before the utterance did")
            if report is not None:
                yield report
