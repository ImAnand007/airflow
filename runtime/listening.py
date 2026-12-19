from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING

from .measurement.local import SpeechTiming
from . import screenwords
from .utterance import RunningCommand, prefer_screen_words

if TYPE_CHECKING:
    from collections.abc import Callable
    from .holdstate import HoldPress
    from .live import LiveCommand


def _level_meter(factory):
    """The meter's floor and ceiling from data/stt.yaml, or the measured defaults."""
    try:
        from transcription import config
        section = config().get("level") or {}
        return factory(float(section.get("floor", 0.004)), float(section.get("ceiling", 0.2)))
    except (OSError, TypeError, ValueError):
        return factory()


def listen(source, backend, live: LiveCommand, default_lang: str, on_partial=None, once: bool = False, activation=None,
           second=None, should_stop=None, endpointer_factory: Callable[[], object] | None = None):
    """Yield a LiveReport per utterance heard on `source` that was meant for the agent.

    Every utterance acted on is finished even when its last decode was empty, or failed. An
    interruption cancels the command; one with no command cancels and drains what it started.

    activation says what is meant for the agent: hold reads the audio between press and release
    (a chord cancels it as a shortcut), wake strips a wake phrase, always or None hears every
    sentence. second re-hears an accepted command whose rules found no verb they know. While a
    command runs the source is still read: what is read is kept for after the command, or heard
    for a stop in a long phase and dropped.

    endpointer_factory makes the utterance endpointer; tests pass a scripted one.
    """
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
    is_rejected = False                   # the utterance could not start: the service is stopping
    voiced = None                         # when the last voiced chunk of this utterance arrived
    pre: deque = deque(maxlen=4)          # audio just before speech was detected: the first sounds of the command
    audio: list = []
    last_raw_text, last_raw_lang = "", default_lang   # last non-empty decode, in case the final one is blank
    stream_error = ""
    screen_limits = screenwords.configured_limits()
    held = HoldBuffer(source, hold, lambda: activation.open)
    command_runner = RunningCommand(live, held, backend)
    utterance_press: HoldPress | None = None

    def is_cancelled() -> bool:
        if not hold:
            return False

        return utterance_press.cancelled if utterance_press is not None else bool(activation.cancelled)

    def accept() -> bool:
        nonlocal active, is_rejected
        if should_stop is not None and should_stop():
            live.ex.stop.set()
            is_rejected = True
            return False
        live.ex.stop.clear()
        active = True
        live.start()
        if live.ex.stop.is_set() or (should_stop is not None and should_stop()):
            live.ex.stop.set()
            active, is_rejected = False, True
            live.cancel()
            return False
        live.speech_started()
        if stream is not None:
            prefer_screen_words(stream, live.pre_snap, screen_limits)
        return True

    def close_utterance(error: str = "", finish=None, is_abandoned: bool = False):
        """Finish the open utterance with what was heard, or cancel and drain it when there was no
        command. Returns its report, if any, and always leaves no job running for the next one.
        finish: how the command is finished; is_abandoned cancels without carrying out a command."""
        nonlocal stream, last, accepted, active, pressed, last_raw_text, last_raw_lang, is_rejected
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
            typing = is_cancelled()
            command = meant(text, lang) if text else None
            if command is not None and not accepted and not typing and not is_rejected:
                accepted = accept()
            if second is not None and accepted and command and not typing and not live.fired:
                better = second.better(audio, text, lang)
                if better is not None:
                    text, lang = better
                    command = meant(text, lang) if text else None
            if accepted and command and not typing:
                if measurement is not None and isinstance(decoding, SpeechTiming):
                    measurement.model(decoding.event(sum(map(len, audio)) / SR, bool(error)))
                try:
                    report = (finish or command_runner.finish)(command, lang, voiced or ep.speech_end_time)
                except Exception as exc:  # noqa: BLE001  finish must not leave the worker or inputs behind
                    error = error or f"{type(exc).__name__}: {exc}"
                    accepted, active = False, False
                    live.cancel()
                if report is not None and error:
                    report.error = report.error or error
            elif accepted or active:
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
            accepted, active, last, is_rejected = False, False, None, False
            last_raw_text, last_raw_lang = "", default_lang
            live.pointing.end()

    pressed = False                       # hold mode: the key is down and the command has been prepared
    current_epoch: int | None = None

    try:
        for item in held.heard_in_order():
            while True:
                captured_at, chunk, is_open, epoch, press = item
                if not hold or epoch is None or epoch == current_epoch:
                    break
                current_epoch = epoch
                pre.clear()
                if stream is not None:
                    report = close_utterance(stream_error, command_runner.finish)
                    stream_error = ""
                    utterance_press = press
                    if report is not None:
                        yield report
                    if once:
                        return
                    continue
                if active:
                    active, accepted, pressed = False, False, False
                    live.cancel()
                elif pressed:
                    pressed = False
                    live.notify("state", value="idle")
                utterance_press = press
                break
            if hold and is_cancelled():
                if stream is not None:
                    close_utterance(stream_error, is_abandoned=True)
                    stream_error = ""
                elif active:
                    active, accepted = False, False
                    live.cancel()
                ep.reset()
                pre.clear()
                was_pressed = pressed
                pressed = bool(is_open)
                if not is_open and was_pressed:
                    live.notify("state", value="idle")
                continue
            ev = ep.feed(chunk)
            if active or pressed:
                live.notify("level", value=meter.level(chunk))
            if hold:
                # The key says whose the sentence is and when it ends; the sound detector only says
                # when the first sound comes (silence is not sent to the speech model, which makes up
                # words for it) and measures the pauses.
                if is_open and not pressed:
                    pressed = True
                    is_rejected = False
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
                if hold:
                    accepted = active
                elif activation is None or activation.mode != "wake":
                    is_rejected = False
                    accepted = accept()
                else:
                    accepted = False
                if hold:
                    # The screen was read when the key went down.
                    prefer_screen_words(stream, live.pre_snap, screen_limits)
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
                if text is not None and not accepted and not is_rejected:
                    accepted = accept()           # the wake phrase was heard: from here on it is a command
                if accepted and not is_cancelled():
                    if fresh and on_partial:
                        on_partial(last)
                    live.update(text or "", lang, ep.quiet_ms, last.words[-1][1] if last.words else 1.0, fresh)
                    if not hold and live.should_close(text or "", lang, ep.quiet_ms):
                        ev = ep.close()
            if ev == "end":
                report = close_utterance(stream_error, command_runner.finish)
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
