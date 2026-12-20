from __future__ import annotations

import re
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from runtime import lang as L, site_catalog

from .token_index import TokenIndex

WORD_MARK = "\u2581"
_FOLDED_ASCII = re.compile(r"[a-z0-9 ]*")


def surface(text: str) -> str:
    """A folded spelling with the word mark as a space, keeping only letters, digits and spaces."""
    if text.isascii() and _FOLDED_ASCII.fullmatch(text):
        return text

    folded = L.fold(text).replace(WORD_MARK, " ")
    return "".join(character for character in folded if character.isalnum() or character == " ")


class HotWords:
    def __init__(self, words):
        self._next: list[dict[str, int]] = [{}]
        self._entries = [surface(word) for word in words]
        for word in self._entries:
            node = 0
            for character in word:
                edge = self._next[node].setdefault(character, len(self._next))
                if edge == len(self._next):
                    self._next.append({})
                node = edge

    def interesting(self, surfaces, index: TokenIndex | None = None) -> list[int]:
        """The token ids whose spelling sits inside a hot word: no other token can ever be
        favoured, so the bonus is computed only over these."""
        haystack = " ".join(self._entries)
        if index is not None:
            return index.interesting(haystack)

        return [token for token, (text, _starts) in enumerate(surfaces) if text.strip() and text.strip() in haystack]

    def _walk(self, node: int, text: str) -> int | None:
        for character in text:
            node = self._next[node].get(character)
            if node is None:
                return None
        return node

    def following(self, state: frozenset[int]) -> set[str]:
        """Return the possible initial characters of continuations from this state."""
        return {character for node in state for character in self._next[node]}

    def advance(self, state, text: str, starts_word: bool) -> frozenset[int]:
        """The prefixes still matched after this token, opening a new word when the token does."""
        return self.advance_folded(state, surface(text), starts_word)

    def advance_folded(self, state: frozenset[int], folded: str, starts_word: bool) -> frozenset[int]:
        """The prefixes still matched after a token whose spelling is already folded."""
        matched = set()
        for node in state:
            end = self._walk(node, folded)
            if end is not None and end != 0:
                matched.add(end)
        if starts_word:
            end = self._walk(0, folded.lstrip())
            if end is not None and end != 0:
                matched.add(end)
        return frozenset(matched)


def token_surfaces(vocabulary) -> list[tuple[str, bool]]:
    """The (folded spelling, opens a word) of every token of the model's vocabulary."""
    return [(surface(token), token.startswith(WORD_MARK)) for token in vocabulary]


def bonus_vector(hot: HotWords, surfaces, state, bonus: float, tokens=None) -> list[float]:
    """One value per vocabulary token plus the blank: the tokens that keep spelling a hot word."""
    values = [0.0] * (len(surfaces) + 1)
    for token in range(len(surfaces)) if tokens is None else tokens:
        text, starts_word = surfaces[token]
        if hot.advance(state, text, starts_word):
            values[token] = bonus
    return values


def pack_verbs(code: str) -> list[str]:
    """The command verbs of one language pack (data/lang/<code>.yaml: fast.verbs)."""
    verbs = (L.load(code).fast or {}).get("verbs") or {}
    return [str(phrase) for phrases in verbs.values() for phrase in phrases or []]


def site_names(code: str) -> list[str]:
    """The names people say for the known sites in one language (data/sites.yaml)."""
    return [str(name) for entry in site_catalog.entries() for name in (entry.get("names") or {}).get(code) or []]


def app_names() -> list[str]:
    """The names of the apps installed on this Mac (runtime/apps.py)."""
    from runtime import apps
    return list(apps.index())


def words_for(code: str, apps: list[str] | None = None) -> list[str]:
    """Every word a command in this language is made of: verbs, site names and app names."""
    names = pack_verbs(code) + site_names(code) + (app_names() if apps is None else apps)
    return sorted({name for name in names if name.strip()})


def hot_words_for(lang: str, languages: list[str] | None) -> list[str]:
    """The hot words of the language being heard, or of every installed one when it is unknown."""
    codes = [lang] if lang and lang != "auto" else list(languages or L.available())
    words = {name for name in app_names() if name.strip()}
    for code in codes:
        words.update(words_for(code, apps=[]))
    return sorted(words)


class HotList:
    def __init__(self, hot: HotWords, surfaces: Sequence[tuple[str, bool]], bonus: float,
                 index: TokenIndex | None = None):
        self.hot = hot
        self.surfaces = surfaces
        self.bonus = bonus
        self.tokens = hot.interesting(surfaces, index)
        self._initial = [0.0] * (len(surfaces) + 1)
        self._continuations: dict[str, list[tuple[int, str]]] = {}
        for token in self.tokens:
            spelling, starts_word = surfaces[token]
            text = surface(spelling)
            if starts_word and hot.advance_folded(frozenset(), text, True):
                self._initial[token] = bonus
            else:
                self._continuations.setdefault(text[:1], []).append((token, text))
        self._values: dict[frozenset[int], list[float]] = {}
        self._screen_bias: dict[tuple[frozenset[int], frozenset[int]], object] = {}

    def values_for(self, state: frozenset[int]) -> list[float]:
        """The bonus of every token in `state`, computed once per state."""
        values = self._values.get(state)
        if values is None:
            values = self._bonus_vector(state)
            self._values[state] = values

        return values

    def _bonus_vector(self, state: frozenset[int]) -> list[float]:
        values = self._initial.copy()
        if not state:
            return values

        for first in self.hot.following(state) | {""}:
            for token, text in self._continuations.get(first, ()):
                if self.hot.advance_folded(state, text, False):
                    values[token] = self.bonus

        return values


def prepare_hot_list(words: list[str], surfaces: Sequence[tuple[str, bool]], bonus: float,
                     index: TokenIndex | None = None) -> HotList | None:
    """A hot list for one utterance (the labels on screen), its first bonus already computed."""
    if not words:
        return None

    hot_list = HotList(HotWords(words), surfaces, bonus, index)
    hot_list.values_for(frozenset())
    return hot_list


class BiasedJoint:
    def __init__(self, joint, vocabulary, hot: HotWords, bonus: float):
        self.joint = joint
        self.bonus = float(bonus)
        self.surfaces = token_surfaces(vocabulary)
        self.token_index = TokenIndex(self.surfaces)
        self._folded_surfaces: list[tuple[str, bool] | None] = [None] * len(self.surfaces)
        self.static = HotList(hot, self.surfaces, self.bonus, self.token_index)
        self.screen: HotList | None = None
        self.state: frozenset[int] = frozenset()
        self.screen_state: frozenset[int] = frozenset()
        self._bias: dict[frozenset[int], object] = {}
        self._lock = threading.Lock()

    def prepare(self, words: list[str]) -> HotList | None:
        """A hot list for one utterance (the labels on screen), its first bonus already computed."""
        return prepare_hot_list(words, self.surfaces, self.bonus, self.token_index)

    def reset(self, screen: HotList | None = None) -> None:
        """Start a new decode with no token emitted yet, keeping the static cache warm."""
        self.state = frozenset()
        self.screen_state = frozenset()
        self.screen = screen

    @contextmanager
    def use_screen(self, screen: HotList | None) -> Iterator[None]:
        """Serialize one decode and detach the screen when it ends, even on error."""
        with self._lock:
            self.reset(screen)
            try:
                yield
            finally:
                self.reset()

    def logits(self, encoder_output, predictor_output):
        """Expose biased scores before advancing the prefix on a chosen token."""
        output = self.joint(encoder_output, predictor_output)
        return output + self._bias_for(output)

    def __call__(self, encoder_output, predictor_output):
        import mlx.core as mx
        biased = self.logits(encoder_output, predictor_output)
        self._advance(int(mx.argmax(biased[0, 0, 0, :len(self.surfaces) + 1])))
        return biased

    def _advance(self, token: int) -> None:
        if token >= len(self.surfaces):
            return

        text, starts_word = self._folded_surface(token)
        self.state = self.static.hot.advance_folded(self.state, text, starts_word)
        if self.screen is not None:
            self.screen_state = self.screen.hot.advance_folded(self.screen_state, text, starts_word)

    def _folded_surface(self, token: int) -> tuple[str, bool]:
        folded = self._folded_surfaces[token]
        if folded is None:
            text, starts_word = self.surfaces[token]
            folded = (surface(text), starts_word)
            self._folded_surfaces[token] = folded

        return folded

    def _bias_for(self, output):
        if self.screen is None:
            return self._static_bias_for(output)

        key = (self.state, self.screen_state)
        bias = self.screen._screen_bias.get(key)
        if bias is None:
            import mlx.core as mx
            screen_values = self._as_array(self.screen.values_for(self.screen_state), output)
            bias = mx.maximum(self._static_bias_for(output), screen_values)
            self.screen._screen_bias[key] = bias

        return bias

    def _static_bias_for(self, output):
        bias = self._bias.get(self.state)
        if bias is None:
            bias = self._as_array(self.static.values_for(self.state), output)
            self._bias[self.state] = bias

        return bias

    @staticmethod
    def _as_array(values: list[float], output):
        import mlx.core as mx
        padded = values + [0.0] * (output.shape[-1] - len(values))
        return mx.array(padded, dtype=mx.float32).astype(output.dtype)


def apply_hotword_bias(model, words, bonus: float):
    """Wrap the model's joint network to favour the tokens of `words`; None when the bias is off."""
    if not words or not bonus:
        return None
    wrapper = BiasedJoint(model.joint, model.vocabulary, HotWords(words), bonus)
    model.joint = wrapper
    return wrapper
