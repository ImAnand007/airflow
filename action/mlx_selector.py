"""The local action selector: a prefilter and a small language model on MLX.

    sel = MLXSelector(adapter="adapters/selector")
    for action in sel.plan("es", "poné la vista de lista", snapshot, []):
        ...

Per decision: the prefilter shortlists about 32 elements of the screen (embeddings, a few
milliseconds once the screen's labels are cached), and the model reads that shortlist and the
command and writes the action lines (greedy decoding). The system prompt, which never changes,
is kept in a warm cache, so each decision only processes the shortlist and the command.

It has the same `plan` interface as the cloud brain, so the session can use either. Nothing
leaves the Mac.
"""
from __future__ import annotations

import gc
import math
import os
import threading
import time
from typing import TYPE_CHECKING, Callable, Iterator

from runtime import environment, routing
from runtime.actions import VERBS, Action, LineStream
from runtime.axtree import ROOT, Snapshot
from runtime.lang import fold
from runtime.measurement import Measurement
from runtime.measurement.local import selector
from runtime.planner import Call
from runtime.playback import TOKEN

from . import prompt as P
from .prefilter import Prefilter, selector_identity

if TYPE_CHECKING:
    import mlx.core as mx

DEFAULT_MODEL = "mlx-community/Qwen3-1.7B-4bit"
MAX_ACTIONS = 3             # more lines than this is not an answer to the command we were given


_TARGET_VERBS = frozenset({"press", "type", "paste", "copy", "scroll", "focus", "drag", "draw"})
_NEEDS_TARGET = frozenset({"press", "focus", "drag"})


def validate(actions: list[Action], shortlist_ids: list[int], allowed_verbs: list[str] | tuple[str, ...],
             screen_ids: set[int] | None = None) -> list[Action]:
    """Keep only what the model was shown; anything else turns the whole reply into one `wait`.

    The model reads a shortlist of element ids and, on a web page, untrusted page text in the
    same prompt. A reply that names an id outside that shortlist (or outside the current
    screen), a verb that is not ours or does not belong to the action's shape, or a wait mixed
    with effects may be the page talking rather than the command; so the whole reply becomes a
    single `wait` (do nothing). Valid replies are capped at MAX_ACTIONS lines.
    """
    allowed, shown = set(allowed_verbs), set(shortlist_ids)
    if screen_ids is not None:
        shown &= set(screen_ids)
    for a in actions:
        if a.verb not in allowed:
            return [Action("wait")]
        if a.verb in _NEEDS_TARGET and a.target is None:
            return [Action("wait")]
        if a.target is not None and (a.verb not in _TARGET_VERBS or a.target not in shown):
            return [Action("wait")]
        if a.verb == "drag" and (a.target2 is None and (a.dx is None or a.dy is None)):
            return [Action("wait")]
        if a.verb == "drag" and a.target2 is not None and a.target2 not in shown:
            return [Action("wait")]
    if any(a.verb == "wait" for a in actions) and any(a.verb != "wait" for a in actions):
        return [Action("wait")]
    return actions[:MAX_ACTIONS]


def _unexpected_open(language: str, command: str, actions: list[Action]) -> bool:
    if not any(action.verb in {"open_app", "open_url", "open_path"} for action in actions):
        return False

    words = tuple(TOKEN.findall(fold(command)))
    return routing.phrases(language).request(words) is not None


def _missing_match(snapshot: Snapshot, candidates: list[int], actions: list[Action]) -> bool:
    shown = set(candidates)
    targets = {target for action in actions for target in (action.target, action.target2) if target is not None}
    descriptions = {selector_identity(element) for target in targets if (element := snapshot.get(target)) is not None}
    if not descriptions:
        return False

    return any(element.id not in shown and element.enabled and not element.offscreen
               and selector_identity(element) in descriptions for element in snapshot.elements)


class MLXSelector:
    cloud = False
    primes_in_background = True
    provider = "mlx"
    measurement: Measurement | None = None

    def __init__(self, model: str | None = None, adapter: str | None = None, max_tokens: int = 48,
                 prefilter: Prefilter | None = None):
        from runtime import mem
        mem.tune_mlx()
        import mlx.core as mx
        from mlx_lm import load
        from mlx_lm.models.cache import make_prompt_cache
        self.mx = mx
        self._load_network = load
        self._make_cache = make_prompt_cache
        from runtime import models
        trained = models.path("selector")          # training/remote/to_mlx.py writes it; a light build fetched it
        self.model_id = model or environment.variable("SELECTOR_MODEL") or trained or DEFAULT_MODEL
        adapter = adapter or environment.variable("SELECTOR_ADAPTER")
        if adapter and not os.path.isabs(adapter):
            adapter = os.path.join(ROOT, adapter)
        self.adapter = adapter if adapter and os.path.isdir(adapter) else None
        name = os.path.relpath(self.model_id, ROOT) if os.path.isabs(self.model_id) else self.model_id
        self.model = name + (" + " + os.path.basename(self.adapter) if self.adapter else "")
        self.max_tokens = max_tokens
        self._lock = threading.RLock()
        self.net = None
        self._static_state = None
        self.ensure()
        self.pre = prefilter or Prefilter()
        self.last = Call(provider=self.provider, model=self.model)
        self.min_confidence = 0.0          # a caller may raise it for requests it trusts less

    def _build(self):
        """Load the network and the state derived from it (the static prompt cache)."""
        net, self.tok = self._load_network(self.model_id, adapter_path=self.adapter)
        self.eos = {self.tok.eos_token_id}
        end = self.tok.convert_tokens_to_ids("<|im_end|>")
        if isinstance(end, int) and end >= 0:
            self.eos.add(end)
        # The system prompt is the same for every decision: read it once.
        text = P.render(self.tok, None, [], "", "", [])
        self._static_text = text[: text.index("Elements:")]
        self._static_ids = self._encode(self._static_text)
        cache = self._make_cache(net)
        net(self.mx.array(self._static_ids)[None], cache=cache)
        self._static_state = [c.state for c in cache]
        self.mx.eval(self._static_state)
        return net

    def ensure(self):
        """Load the network if it was let go, and return it."""
        with self._lock:
            if self.net is None:
                self.net = self._build()
            return self.net

    def _clear_transient_state(self) -> None:
        previous = getattr(self, "last", None)
        model = getattr(self, "model", getattr(previous, "model", ""))
        self.last = Call(provider=self.provider, model=model)
        prefilter = getattr(self, "pre", None)
        cache = getattr(prefilter, "cache", None)
        if cache is not None:
            cache.clear()

    def release(self) -> bool:
        """Drop the network and its static prompt cache. False when there was nothing to let go."""
        with self._lock:
            self._clear_transient_state()
            if self.net is None:
                return False
            self.net = None
            self._static_state = None
            gc.collect()
            self.mx.clear_cache()
            return True

    def clear_history(self) -> None:
        """Forget the last call and the prefilter's label cache without unloading the model."""
        with self._lock:
            self._clear_transient_state()

    def _encode(self, text: str) -> list[int]:
        return self.tok.encode(text, add_special_tokens=False)

    def resolve_reference(self, text: str) -> str:
        """Propose a subject in isolation from the action cache."""
        from .reference import extract

        with self._lock:
            return extract(self.ensure(), self.tok, text)

    def similarities(self, command: str, labels: list[str]) -> list[float]:
        """Compare screen labels locally under the selector lifecycle lock."""
        with self._lock:
            return self.pre.similarities(command, labels)

    def prime(self, snap: Snapshot | None) -> float:
        """Embed the screen's labels ahead of time (called when speech starts). Milliseconds."""
        with self._lock:
            self.ensure()
            if snap is None:
                return 0.0
            t0 = time.perf_counter()
            self.pre.labels([f"{e.kind} {e.label}" for e in snap.elements if e.label])
            return round((time.perf_counter() - t0) * 1e3, 1)

    def _decode_tokens(self, step: Callable[[mx.array], mx.array], first_input: mx.array
                       ) -> Iterator[tuple[int, float]]:
        """Greedy-decode the reply from a step function, one device sync per token.

        Args:
            step: Given the previous token ids, returns the next token's logits.
            first_input: Token ids that start the reply.

        Yields:
            Each chosen token id and its probability, until an end token or `max_tokens`.
        """
        logits = step(first_input)
        for _ in range(self.max_tokens):
            next_token = self.mx.argmax(logits, axis=-1)
            log_prob = (self.mx.take_along_axis(logits, next_token[:, None], axis=-1)[:, 0]
                        - self.mx.logsumexp(logits, axis=-1))
            self.mx.async_eval(next_token, log_prob)
            token = int(next_token.item())
            if token in self.eos:
                return
            yield token, math.exp(float(log_prob.item()))
            logits = step(next_token[:, None])

    def decide(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str]) -> tuple[str, Call]:
        """The model's reply as text, and what it cost. Holds the model for the whole decision."""
        with self._lock:
            self.ensure()
            return self._decide(lang, transcript, snap, history)

    def _decide(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str]) -> tuple[str, Call]:
        mx = self.mx
        call = Call(provider=self.provider, model=self.model)
        t0 = time.perf_counter()
        ids = self.pre.top(snap, transcript, P.K) if snap is not None else []
        call.ms_prefilter = round((time.perf_counter() - t0) * 1e3, 1)
        text = P.render(self.tok, snap, ids, lang, transcript, history)
        assert text.startswith(self._static_text)
        new = self._encode(text[len(self._static_text):])
        cache = self._make_cache(self.net)
        for c, s in zip(cache, self._static_state):
            c.state = s

        def next_logits(token_ids: mx.array) -> mx.array:
            # Only the last prompt position becomes a token, so the output head stays on it.
            hidden = self.net.model(token_ids, cache=cache)[:, -1, :]
            if self.net.args.tie_word_embeddings:
                logits = self.net.model.embed_tokens.as_linear(hidden)
            else:
                logits = self.net.lm_head(hidden)
            return logits.astype(mx.float32)

        out: list[int] = []
        probs: list[float] = []
        for token, probability in self._decode_tokens(next_logits, mx.array(new)[None]):
            if call.ms_first_token is None:
                call.ms_first_token = round((time.perf_counter() - t0) * 1e3, 1)
            out.append(token)
            probs.append(probability)
        call.text = self.tok.decode(out).strip()
        call.confidence = round(min(probs), 3) if probs else 0.0        # the least certain token of the reply
        call.prompt_tokens, call.completion_tokens = len(new), len(out)       # tokens actually processed
        call.tokens_without_cache = len(self._static_ids) + len(new)
        call.candidates = ids
        call.ms_total = round((time.perf_counter() - t0) * 1e3, 1)
        call.ms_first_line = call.ms_total
        call.cost_usd = 0.0
        return call.text, call

    def plan(self, lang: str, transcript: str, snap: Snapshot | None, history: list[str]) -> Iterator[Action]:
        """Measure every decision, including drafts and abstentions."""
        call = None
        try:
            text, call = self.decide(lang, transcript, snap, history)
        finally:
            if self.measurement is not None:
                self.measurement.model(selector(call))

        self.last = call
        if call.confidence < self.min_confidence:
            call.skipped = True                    # not sure enough for what was asked: do nothing
            return
        lines = LineStream()
        acts = lines.feed(text + "\n")
        call.errors = lines.errors
        if call.errors:
            yield Action("wait")
            return

        screen_ids = {e.id for e in snap.elements} if snap is not None else None
        checked = validate(acts, call.candidates, VERBS, screen_ids=screen_ids)
        if _unexpected_open(lang, transcript, checked) or (
            snap is not None and _missing_match(snap, call.candidates, checked)
        ):
            yield Action("wait")
            return

        yield from checked
