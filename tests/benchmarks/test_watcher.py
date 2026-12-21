from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from benchmark.watcher import Watcher
from benchmark.watcher.backend import (
    DecisionConfiguration,
    FrozenBackend,
    _load_local_model,
    load_decision_configuration,
    parse_decision_configuration,
    validate_readout_shape,
)

FULL_METADATA = {
    "attention_mode": "noncausal_full_attention",
    "pooling": "last",
    "readout_dtype": "float32",
    "format_id": "d3-code-readout-v1",
    "prompt": "d3",
}
FULL_PREFIX = ["A", "B"] + [f"code_{index}" for index in range(252)]
FULL_CODES = FULL_PREFIX + ["code_252"]


class FakeWatcherProcessor:
    def __init__(self, tensors: object, picture: Image.Image) -> None:
        self._tensors = tensors
        self._picture = picture

    def __call__(
        self,
        text: list[str],
        images: list[Image.Image],
        return_tensors: str,
    ) -> dict[str, object]:
        assert text == ["<|image_pad|> A or B"]
        assert images == [self._picture]
        assert return_tensors == "pt"
        return {
            "input_ids": self._tensors.input_ids,
            "attention_mask": self._tensors.attention_mask,
            "pixel_values": self._tensors.pixel_values,
            "image_grid_thw": self._tensors.image_grid_thw,
            "mm_token_type_ids": self._tensors.mm_token_type_ids,
        }


class FakeEmbedding:
    def __init__(self, torch_module: object, input_ids: object) -> None:
        self._torch = torch_module
        self._input_ids = input_ids

    def __call__(self, ids: object) -> object:
        assert ids is self._input_ids
        return self._torch.zeros((1, 3, 2), dtype=self._torch.bfloat16)


class FakeWatcherModel:
    def __init__(self, torch_module: object, events: list[str], tensors: object) -> None:
        self._torch = torch_module
        self._events = events
        self._tensors = tensors
        self.position_calls = 0
        self.forward_calls = 0

    def get_input_embeddings(self) -> FakeEmbedding:
        return FakeEmbedding(self._torch, self._tensors.input_ids)

    def compute_3d_position_ids(self, **kwargs: object) -> object:
        self.position_calls += 1
        self._events.append("position_ids")
        assert self.forward_calls == 0
        assert kwargs["input_ids"] is self._tensors.input_ids
        assert kwargs["image_grid_thw"] is self._tensors.image_grid_thw
        assert kwargs["video_grid_thw"] is None
        assert kwargs["mm_token_type_ids"] is self._tensors.mm_token_type_ids
        assert kwargs["cache"] is None
        assert kwargs["attention_mask"] is self._tensors.attention_mask
        assert isinstance(kwargs["attention_mask"], self._torch.Tensor)
        assert tuple(kwargs["inputs_embeds"].shape) == (1, 3, 2)
        return self._tensors.expected_position_ids

    def __call__(self, **kwargs: object) -> SimpleNamespace:
        self.forward_calls += 1
        self._events.append("model")
        assert self.position_calls == 1
        assert kwargs["use_cache"] is False
        assert kwargs["position_ids"] is self._tensors.expected_position_ids
        assert kwargs["input_ids"] is self._tensors.input_ids
        assert kwargs["pixel_values"] is self._tensors.pixel_values
        mask = kwargs["attention_mask"]
        assert isinstance(mask, dict)
        assert mask["linear_attention"] is None
        assert self._torch.equal(
            mask["full_attention"],
            self._tensors.attention_mask.bool()[:, None, None, :],
        )
        hidden_states = self._torch.tensor(
            [[[9.0, 9.0], [8.0, 8.0], [1.0, 0.0]]],
            dtype=self._torch.bfloat16,
        )
        return SimpleNamespace(last_hidden_state=hidden_states)


class FakeLoadedModel:
    def to(self, device: str) -> FakeLoadedModel:
        return self

    def eval(self) -> FakeLoadedModel:
        return self

    def requires_grad_(self, requires_grad: bool) -> FakeLoadedModel:
        return self


class FakeLoader:
    def __init__(self, kind: str, calls: list[dict[str, object]]) -> None:
        self._kind = kind
        self._calls = calls

    def from_pretrained(self, directory: str, **kwargs: object) -> FakeLoadedModel:
        self._calls.append({"kind": self._kind, "directory": directory, **kwargs})
        return FakeLoadedModel()


def test_decision_configuration_accepts_positive_finite_temperature_and_ordered_codes(tmp_path: Path) -> None:
    document = {"temperature": 1.5, "codes": ["A", "B"]}
    (tmp_path / "decision_config.json").write_text(json.dumps(document), encoding="utf-8")

    configuration = load_decision_configuration(tmp_path)

    assert configuration == DecisionConfiguration(temperature=1.5, codes=("A", "B"))


def test_decision_configuration_accepts_two_codes_with_required_metadata() -> None:
    document = {"temperature": 1.0, "codes": ["A", "B"], **FULL_METADATA}

    configuration = parse_decision_configuration(document)

    assert configuration == DecisionConfiguration(temperature=1.0, codes=("A", "B"))


def test_decision_configuration_accepts_full_code_set_with_required_metadata(tmp_path: Path) -> None:
    document = {"temperature": 1.0, "codes": FULL_CODES, **FULL_METADATA}
    (tmp_path / "decision_config.json").write_text(json.dumps(document), encoding="utf-8")

    configuration = load_decision_configuration(tmp_path)

    assert configuration == DecisionConfiguration(temperature=1.0, codes=tuple(FULL_CODES))


@pytest.mark.parametrize("key", list(FULL_METADATA))
def test_parse_decision_configuration_requires_metadata_for_full_code_set(key: str) -> None:
    metadata = {name: value for name, value in FULL_METADATA.items() if name != key}

    with pytest.raises(ValueError, match="metadata"):
        parse_decision_configuration({"temperature": 1.0, "codes": FULL_CODES, **metadata})


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("attention_mode", "causal"),
        ("pooling", "mean"),
        ("readout_dtype", "float16"),
        ("format_id", "other"),
        ("prompt", "other"),
    ],
)
def test_parse_decision_configuration_rejects_incompatible_full_metadata(key: str, value: str) -> None:
    document = {"temperature": 1.0, "codes": FULL_CODES, **FULL_METADATA, key: value}

    with pytest.raises(ValueError, match="metadata"):
        parse_decision_configuration(document)


@pytest.mark.parametrize(("key", "value"), [("attention_mode", "causal"), ("pooling", "mean"), ("prompt", "other")])
def test_parse_decision_configuration_rejects_incompatible_two_code_metadata(key: str, value: str) -> None:
    document = {"temperature": 1.0, "codes": ["A", "B"], key: value}

    with pytest.raises(ValueError, match="metadata"):
        parse_decision_configuration(document)


@pytest.mark.parametrize("temperature", [0, -0.5, math.nan, math.inf, -math.inf, True, "1", None])
def test_parse_decision_configuration_rejects_invalid_temperature(temperature: object) -> None:
    with pytest.raises(ValueError, match="temperature"):
        parse_decision_configuration({"temperature": temperature, "codes": ["A", "B"]})


@pytest.mark.parametrize("codes", [["B", "A"], ["A"], ["A", "C"], "AB", None, ["a", "b"]])
def test_parse_decision_configuration_rejects_wrong_code_order(codes: object) -> None:
    with pytest.raises(ValueError, match="codes"):
        parse_decision_configuration({"temperature": 1.0, "codes": codes})


@pytest.mark.parametrize(
    "codes",
    [
        FULL_PREFIX + ["code_0"],
        FULL_PREFIX + [""],
        FULL_PREFIX + [1],
        ["A", "C"] + FULL_PREFIX[1:],
    ],
)
def test_parse_decision_configuration_rejects_invalid_full_code_sets(codes: list[object]) -> None:
    with pytest.raises(ValueError, match="codes"):
        parse_decision_configuration({"temperature": 1.0, "codes": codes, **FULL_METADATA})


@pytest.mark.parametrize("raw", [[], {"codes": ["A", "B"]}, {"temperature": 1.0}])
def test_parse_decision_configuration_rejects_incomplete_documents(raw: object) -> None:
    with pytest.raises(ValueError):
        parse_decision_configuration(raw)


def test_load_decision_configuration_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cannot read decision configuration"):
        load_decision_configuration(tmp_path)


def test_load_decision_configuration_rejects_malformed_json(tmp_path: Path) -> None:
    (tmp_path / "decision_config.json").write_text("{", encoding="utf-8")

    with pytest.raises(ValueError, match="cannot read decision configuration"):
        load_decision_configuration(tmp_path)


def test_watcher_rejects_missing_directory_before_loading_dependencies(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not exist"):
        Watcher(tmp_path / "missing")


def test_watcher_rejects_missing_decision_configuration_before_loading_dependencies(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="decision configuration"):
        Watcher(tmp_path)


def test_validate_readout_shape_accepts_expected_weight_shape() -> None:
    validate_readout_shape((255, 1024))


@pytest.mark.parametrize("shape", [(254, 1024), (255, 1023), (1024, 255), (2, 2)])
def test_validate_readout_shape_rejects_unexpected_shapes(shape: tuple[int, int]) -> None:
    with pytest.raises(ValueError, match="shape"):
        validate_readout_shape(shape)


def test_load_local_model_uses_safetensors_and_local_files(tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []
    transformers_module = SimpleNamespace(
        AutoProcessor=FakeLoader("processor", calls),
        Qwen3_5Model=FakeLoader("model", calls),
    )
    torch_module = SimpleNamespace(bfloat16="bfloat16")

    _load_local_model(transformers_module, torch_module, tmp_path)

    model_call = next(call for call in calls if call["kind"] == "model")
    processor_call = next(call for call in calls if call["kind"] == "processor")
    assert model_call["use_safetensors"] is True
    assert model_call["local_files_only"] is True
    assert model_call["trust_remote_code"] is False
    assert model_call["attn_implementation"] == "sdpa"
    assert processor_call["local_files_only"] is True
    assert processor_call["trust_remote_code"] is False


def test_probability_prepares_full_attention_mask_and_reads_weighted_logits() -> None:
    torch = pytest.importorskip("torch")
    events: list[str] = []
    picture = Image.new("RGB", (2, 2))
    tensors = SimpleNamespace(
        input_ids=torch.tensor([[4, 5, 6]], dtype=torch.long),
        attention_mask=torch.tensor([[1, 1, 1]], dtype=torch.long),
        image_grid_thw=torch.tensor([[1, 2, 2]], dtype=torch.long),
        mm_token_type_ids=torch.tensor([[0, 1, 1]], dtype=torch.long),
        pixel_values=torch.zeros((4, 3), dtype=torch.bfloat16),
        expected_position_ids=torch.zeros((4, 1, 3), dtype=torch.long),
    )
    backend = FrozenBackend(
        torch_module=torch,
        processor=FakeWatcherProcessor(tensors, picture),
        model=FakeWatcherModel(torch, events, tensors),
        readout_weight=torch.tensor([[1.0, 0.0], [0.0, 2.0]], dtype=torch.float32),
        configuration=DecisionConfiguration(temperature=2.0, codes=("A", "B")),
    )

    probability = backend.probability("<|image_pad|> A or B", (picture,))

    assert probability == pytest.approx(1.0 / (1.0 + math.exp(0.5)))
    assert events == ["position_ids", "model"]
