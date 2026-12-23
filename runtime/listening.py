from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING

from .audio_stop import StopMark, authorize_stop, capture_stop, may_replay
from .command_owner import VoiceLease
from .hearing import check_destination, rehear
from .measurement.local import SpeechTiming
from . import negation, replay_audio, screenwords
from .partial_confidence import partial_confidence
from .utterance import RunningCommand, feed_command, finish_stream, level_meter as _level_meter, prefer_screen_words

if TYPE_CHECKING:
    from collections.abc import Callable
    from .holdstate import HoldPress
    from .live import LiveCommand


def listen(source, backend, live: LiveCommand, default_lang: str, on_partial=None, once: bool = False, activation=None,
           second=None, should_stop=None, endpointer_factory: Callable[[], object] | None = None):
    """Yield one report for each accepted utterance, releasing every voice lease on exit."""
    from .audio import SR, Endpointer, LevelMeter, stream_origin
    from .holdbuffer import HoldBuffer
    from collections import deque
    hold = activation is not None and activation.mode == "hold"
    meant = (lambda text, lang: activation.text(text, lang)) if activation is not None else (lambda text, lang: text)
    ep = (endpointer_factory or Endpointer)()
    meter = _level_meter(LevelMeter)
    measurement = getattr(live, "measurement", None)
    decoding = nullcontext()
    stream = last = None
    accepted = False                      # this utterance is for the agent: the command has been started
    active = False                        # an utterance is open (a key was pressed, or speech began)
    is_rejected = False                   # the utterance could not start: the service is stopping
    utterance_stop: StopMark | None = None  # stop state captured at this utterance's first chunk or key
    voiced = None                         # when the last voiced chunk of this utterance arrived
    pre: deque = deque(maxlen=4)          # audio just before speech was detected: the first sounds of the command
    replay = replay_audio.ReplayAudio(second is not None)
    last_raw_text, last_raw_lang = "", default_lang   # last non-empty decode, in case the final one is blank
    stream_error = ""
    screen_limits = screenwords.configured_limits()
    held = HoldBuffer(source, hold, lambda: activation.open)
    command_runner = RunningCommand(live, held, backend)
    voice = VoiceLease(live)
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
        if not voice.acquire():
            is_rejected = True
            return False
        try:
            if not authorize_stop(live.ex.stop, utterance_stop or capture_stop(live.ex.stop)):
                active, is_rejected = False, True
                voice.finish()
                return False
            active = True
            live.start()
        except BaseException:
            voice.abandon(active)
            active = False
            raise
        if live.ex.stop.is_set() or (should_stop is not None and should_stop()):
            live.ex.stop.set()
            active, is_rejected = False, True
            voice.cancel()
            return False
        live.speech_started()
        if stream is not None:
            prefer_screen_words(stream, live.pre_snap, screen_limits)
        return True

    def close_utterance(error: str = "", finish=None, is_abandoned: bool = False):
        """Finish the open utterance and return its report, leaving no job for the next one."""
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
                    voice.abandon(True)
                if error and not is_rejected:
                    live.notify("error", message=error)
                return None
            text, lang, u = "", "", None
            if current_stream is not None:
                u, error = finish_stream(current_stream, decoding, error)
                if u is not None:
                    text, lang = (getattr(u, "text", "") or "").strip(), (getattr(u, "lang", "") or "")
            if not text and (live.fired or live.submitted) and last_raw_text:
                text, lang = last_raw_text, last_raw_lang
            lang = lang or default_lang
            typing = is_cancelled()
            command = meant(text, lang) if text else None
            if command is not None and not accepted and not typing and not is_rejected:
                accepted = accept()
            if not accepted and not typing:
                voice.stop_other_command(command or text, command is not None)
            if second is not None and accepted and command and not typing and not live.fired and replay.is_available:
                current = may_replay(live.ex.stop, utterance_stop, should_stop)
                skip = not current or negation.guard(command, lang).holds
                better = None if skip else rehear(live, second, replay.chunks, text, lang)
                review = not skip and better is None and command == text and not is_cancelled()
                if review:
                    current = may_replay(live.ex.stop, utterance_stop, should_stop)
                if review and current:
                    better = check_destination(live, second, replay.chunks, command, lang,
                                               partial_confidence(u), backend, getattr(u, "token_floor", 0.0))
                if not current or is_cancelled() or not may_replay(live.ex.stop, utterance_stop, should_stop):
                    command = None
                elif better is not None:
                    text, lang = better
                    command = meant(text, lang) if text else None
            if accepted and command and not typing:
                voice.hear(u)
                if measurement is not None and isinstance(decoding, SpeechTiming):
                    measurement.model(decoding.event(replay.samples / SR, bool(error)))
                try:
                    report = (finish or command_runner.finish)(command, lang, voiced or ep.speech_end_time)
                except Exception as exc:  # noqa: BLE001  finish must not leave the worker or inputs behind
                    error = error or f"{type(exc).__name__}: {exc}"
                    accepted, active = False, False
                    voice.cancel(has_failed=True)
                if report is not None and error:
                    report.error = report.error or error
            elif accepted or active:
                accepted, active = False, False
                voice.cancel()
            if error and not is_rejected:
                live.notify("error", message=error)
            return report
        except BaseException:
            voice.abandon(True)
            raise
        finally:
            accepted, active, last, is_rejected = False, False, None, False
            last_raw_text, last_raw_lang = "", default_lang
            replay.release()
            try:
                voice.finish()
            except BaseException:
                if not is_abandoned:
                    raise

    pressed = False                       # hold mode: the key is down and the command has been prepared
    current_epoch: int | None = None

    try:
        for item in held.heard_in_order():
            item_stop = held.current_stop_mark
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
                    active = accepted = False
                    voice.cancel()
                elif pressed and not is_rejected:
                    live.notify("state", value="idle")
                pressed = is_rejected = False
                utterance_press = press
                break
            if hold and is_cancelled():
                was_rejected = is_rejected
                if stream is not None:
                    close_utterance(stream_error, is_abandoned=True)
                    stream_error = ""
                elif active:
                    active, accepted = False, False
                    voice.cancel()
                ep.reset()
                pre.clear()
                was_pressed = pressed
                pressed = bool(is_open)
                is_rejected = was_rejected if is_open else False
                if not is_open and was_pressed and not was_rejected:
                    live.notify("state", value="idle")
                continue
            ev = ep.feed(chunk)
            if (active or pressed) and not is_rejected:
                live.notify("level", value=meter.level(chunk))
            if hold:
                # The key says whose the sentence is and when it ends; silence is never sent to decode.
                if is_open and not pressed:
                    pressed = True
                    is_rejected = False
                    utterance_stop = item_stop or capture_stop(live.ex.stop)
                    accept()                      # read the screen while the user draws breath
                elif not is_open and pressed and stream is None:
                    pressed = False               # pressed and let go without a word
                    if active:
                        voice.cancel()
                        active = False
                    elif not is_rejected:
                        live.notify("state", value="idle")
                    is_rejected = False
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
                stream, last, voiced = getattr(backend, "command_stream", backend.stream)(), None, None
                if measurement is not None:
                    decoding = SpeechTiming(getattr(backend, "name", ""))
                # The pointer is read only while the sentence is open; its origin is when the first audio was captured.
                voice.stream_started(stream_origin(captured_at, [*pre, chunk]))
                stream_error, last_raw_text, last_raw_lang = "", "", default_lang
                replay.begin(pre)                     # this sentence's audio, kept until it ends, for a second hearing
                if not hold:
                    utterance_stop = item_stop or capture_stop(live.ex.stop)
                if hold:
                    accepted = active
                elif activation is None or activation.mode != "wake":
                    is_rejected = False
                    accepted = accept()
                else:
                    accepted = False
                if hold and accepted:
                    prefer_screen_words(stream, live.pre_snap, screen_limits)
                with decoding:
                    while pre:
                        feed_command(stream, pre.popleft(), captured_at if hold else None)
            voiced = ep.speech_end_time or voiced
            replay.append(chunk)
            fresh = False
            try:
                with decoding:
                    updates = feed_command(stream, chunk, captured_at if hold else None)
            except Exception as exc:  # noqa: BLE001  a broken decode ends the utterance instead of the listener
                stream_error = f"{type(exc).__name__}: {exc}"
                updates, ev = (), "end"
                ep.reset()
            for u in updates or ():
                last, fresh = u, True
            if updates is not None and last is not None and ev != "end":
                lang = last.lang or default_lang
                text = meant(last.text, lang)
                if (last.text or "").strip():
                    last_raw_text, last_raw_lang = last.text.strip(), lang
                if text is not None and not accepted and not is_rejected:
                    accepted = accept()           # the wake phrase was heard: from here on it is a command
                if accepted and not is_cancelled():
                    if fresh:
                        voice.hear(last)
                    if fresh and on_partial:
                        on_partial(last)
                    live.update(text or "", lang, ep.quiet_ms, partial_confidence(last), fresh)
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
