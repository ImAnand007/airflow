from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

ENTROPY_EPSILON = 1e-10

if TYPE_CHECKING:
    import mlx.core as mx
    from parakeet_mlx.alignment import AlignedResult
    from parakeet_mlx.parakeet import ParakeetTDT


@dataclass
class Position:
    frame: int = 0
    emitted: int = 0

    def advance(self, duration: int, maximum: int) -> None:
        """Respect the symbol limit even when the model predicts zero duration."""
        self.emitted = self.emitted + 1 if not duration else 0
        self.frame += duration
        if self.emitted >= maximum:
            self.frame += 1
            self.emitted = 0


def _decision(logits: mx.array, blank: int) -> tuple[int, int, float]:
    import mlx.core as mx

    tokens = logits[:blank + 1]
    symbol = mx.argmax(tokens)
    duration = mx.argmax(logits[blank + 1:])
    probabilities = mx.softmax(tokens)
    entropy = -mx.sum(probabilities * mx.log(probabilities + ENTROPY_EPSILON))
    confidence = 1 - entropy / mx.log(mx.array(blank + 1, dtype=probabilities.dtype))
    mx.eval(symbol, duration, confidence)
    return int(symbol), int(duration), float(confidence)


def decode(model: ParakeetTDT, mel: mx.array) -> AlignedResult:
    """Decode one biased TDT stream with a single device synchronization per step."""
    import mlx.core as mx
    from parakeet_mlx.alignment import AlignedToken, sentences_to_result, tokens_to_sentences
    from parakeet_mlx.tokenizer import decode as spelling

    features, lengths = model.encoder(mel[None] if mel.ndim == 2 else mel)
    length, blank = int(lengths[0]), len(model.vocabulary)
    position = Position()
    tokens = []
    prediction, state = model.decoder(None, None)
    while position.frame < length:
        frame = features[:, position.frame:position.frame + 1]
        logits = model.joint.logits(frame, prediction.astype(features.dtype))
        symbol, index, confidence = _decision(logits[0, 0, 0], blank)
        duration = model.durations[index]
        if symbol != blank:
            model.joint._advance(symbol)
            start = position.frame * model.time_ratio
            text = spelling([symbol], model.vocabulary)
            tokens.append(AlignedToken(symbol, text, start, duration * model.time_ratio, confidence))
            if position.frame + duration < length:
                previous = tuple(layer.astype(features.dtype) for layer in state)
                prediction, state = model.decoder(mx.array([[symbol]]), previous)
        position.advance(duration, model.max_symbols)
    return sentences_to_result(tokens_to_sentences(tokens))
