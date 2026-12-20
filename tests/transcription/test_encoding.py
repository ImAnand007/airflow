import numpy as np
import pytest

from transcription.likelihood import Encoding, encode_once, share_encoding


def _encode(model: object, audio: np.ndarray) -> Encoding:
    return Encoding(model, audio, object(), object())


def test_reuse_is_limited_to_one_model_and_identical_samples() -> None:
    model = object()
    audio = np.ones(40)
    with share_encoding():
        first = encode_once(model, audio, _encode)
        assert encode_once(model, audio.copy(), _encode) is first
        assert encode_once(model, np.zeros(40), _encode) is not first
        assert encode_once(object(), np.zeros(40), _encode).model is not model

    assert encode_once(model, audio, _encode) is not first


def test_failed_hearing_discards_its_features() -> None:
    model = object()
    audio = np.ones(40)
    with pytest.raises(RuntimeError), share_encoding():
        first = encode_once(model, audio, _encode)
        raise RuntimeError("interrupted")

    with share_encoding():
        assert encode_once(model, audio, _encode) is not first
