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
    utterance that was acted on is finished, even when its last decode came back empty, failed
    or was interrupted; one that produced no command cancels and drains what it had started.

    activation (runtime.activation.Activation) says what "meant for the agent" is:
    - hold: the audio between the key going down and coming up is the command. The release ends
      it at once, with no wait for silence; a pause while the key is held does not.
    - wake: every sentence is transcribed, and only one that starts with the wake phrase is a
      command (the phrase is removed). Until the phrase is heard nothing is shown or prepared.
    - always, or None: every sentence is a command.

    second (stt.second.SecondOpinion): when nothing was acted on and the rules find no verb they
    know in the final transcript, the sentence's audio is heard again by a per-language model.

    While a command is carried out the source is still read. What is read then is kept and heard
    once the command ends, in order, as if it had been read then; but while the command is in a
    long phase (live.long_running) it is only heard for a spoken stop, and then dropped.

    endpointer_factory makes the utterance endpointer; tests pass a scripted one, the real
    Endpointer is the default."""
    from .audio import SR, Endpointer, LevelMeter, capture_time, stream_origin, unstamped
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
    chunks = iter(source)
    held_back: deque = deque()            # (capture time, samples, key down) read while a command ran
    source_ended = False
    source_failure: BaseException | None = None

    def read(raw) -> tuple:
        """One chunk off the source: when it was captured, its samples, and in hold mode whether
        the key was down when it was read."""
        return capture_time(raw), unstamped(raw), (activation.open if hold else None)

    def heard_in_order():
        """The chunks to hear, in the order they were read: first those read while a command ran,
        then what the source raised meanwhile, then the source itself."""
        nonlocal source_failure
        while True:
            while held_back:
                yield held_back.popleft()
            if source_failure is not None:
                failure, source_failure = source_failure, None
                raise failure
            if source_ended:
                return
            try:
                raw = next(chunks)
            except StopIteration:
                return
            yield read(raw)

    def finish_while_listening(command: str, lang: str, t_end):
        """live.finish on a thread of its own, while this thread goes on reading the source: what is
        read is kept for after the command, or heard for a stop in a long phase. start() and
        update() are only called from the loop below, never while this runs."""
        nonlocal source_ended, source_failure
        finished: Future = Future()
        threading.Thread(target=_finish_into, args=(finished, functools.partial(live.finish, command, lang, t_end)),
                         name="command", daemon=True).start()
        stop_listener = StopListener(backend, live.long_running, live.ex.stop)
        while not finished.done():
            try:
                raw = next(chunks)
            except StopIteration:
                source_ended = True
                break
            except BaseException as failure:  # noqa: BLE001  raised once the command has ended, where it was read
                source_failure = failure
                if not isinstance(failure, Exception):
                    live.ex.stop.set()            # the process is being interrupted: the command ends now
                break
            heard = read(raw)
            if not stop_listener.hear(heard[1], heard[2]):
                held_back.append(heard)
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

    def close_utterance(error: str = "", finish=None):
        """Finish the open utterance with what was heard, or cancel and drain it when there was no
        command. Returns its report, if any, and always leaves no job running for the next one.
        finish: how the command is finished, live.finish on this thread when not given."""
        nonlocal stream, last, accepted, active, pressed, last_raw_text, last_raw_lang
        if stream is None and not accepted and not active:
            return None
        text, lang, u = "", "", None
        if stream is not None:
            try:
                with decoding:
                    u = stream.finish()
            except Exception as exc:  # noqa: BLE001  a failed final decode still ends the utterance
                error = error or f"{type(exc).__name__}: {exc}"
            stream = None
            if hold:
                ep.reset()
                pressed = False
            if u is not None:
                live.pointing.hear(u)
                text, lang = (getattr(u, "text", "") or "").strip(), (getattr(u, "lang", "") or "")
        if not text and (live.fired or live.submitted) and last_raw_text:
            # Acted on a partial: the command still has to be closed with the words that started it.
            text, lang = last_raw_text, last_raw_lang
        lang = lang or default_lang
        if second is not None and text and not live.fired:
            better = second.better(audio, text, lang)
            if better is not None:
                text, lang = better
        command = meant(text, lang) if text else None
        typing = hold and activation is not None and activation.cancelled and not live.fired   # a shortcut, not a request
        if command is not None and not accepted and not typing:
            accepted = True
            accept()
        report = None
        if accepted and command and not typing:
            if measurement is not None and isinstance(decoding, SpeechTiming):
                measurement.model(decoding.event(sum(map(len, audio)) / SR, bool(error)))
            try:
                report = (finish or live.finish)(command, lang, voiced or ep.speech_end_time)
            except Exception as exc:  # noqa: BLE001  finish must not leave the worker or inputs behind
                error = error or f"{type(exc).__name__}: {exc}"
                live.cancel()
            if report is not None and error:
                report.error = report.error or error
        elif accepted:
            live.cancel()
        if error:
            live.notify("error", message=error)
        live.pointing.end()
        accepted, active, last = False, False, None
        last_raw_text, last_raw_lang = "", default_lang
        return report

    pressed = False                       # hold mode: the key is down and the command has been prepared

    try:
        for captured_at, chunk, is_open in heard_in_order():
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
        close_utterance("the listener was closed mid-utterance")
        raise
    except BaseException:
        close_utterance("the audio source failed mid-utterance")
        raise
    else:
        if stream is not None or accepted or active:
            report = close_utterance("the audio source ended before the utterance did")
            if report is not None:
                yield report
