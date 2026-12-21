from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

EXPECTED_CODES = ("A", "B")
FULL_CODE_COUNT = 255
REQUIRED_DECISION_METADATA = {
    "attention_mode": "noncausal_full_attention",
    "pooling": "last",
    "readout_dtype": "float32",
    "format_id": "d3-code-readout-v1",
    "prompt": "d3",
}
DECISION_CONFIGURATION_NAME = "decision_config.json"
READOUT_NAME = "readout.safetensors"
READOUT_WEIGHT_KEY = "weight"
READOUT_WEIGHT_SHAPE = (255, 1024)
FULL_ATTENTION_KEY = "full_attention"
LINEAR_ATTENTION_KEY = "linear_attention"


@dataclass(frozen=True)
class DecisionConfiguration:
    temperature: float
    codes: tuple[str, ...]


def parse_decision_configuration(raw: object) -> DecisionConfiguration:
    """Parse and validate a decision configuration document."""
    if not isinstance(raw, Mapping):
        raise ValueError("decision configuration must be a JSON object")

    temperature = _parse_temperature(raw.get("temperature"))
    codes = _parse_codes(raw.get("codes"))
    _validate_decision_metadata(raw, requires_complete=len(codes) == FULL_CODE_COUNT)
    return DecisionConfiguration(temperature=temperature, codes=codes)


def _parse_temperature(raw: object) -> float:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError("decision temperature must be a number")

    temperature = float(raw)
    if not math.isfinite(temperature) or temperature <= 0.0:
        raise ValueError("decision temperature must be finite and positive")

    return temperature


def _parse_codes(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        raise ValueError("decision codes must be a list")

    codes = tuple(raw)
    if not all(isinstance(code, str) and code for code in codes):
        raise ValueError("decision codes must be nonempty strings")

    if codes == EXPECTED_CODES:
        return EXPECTED_CODES

    is_full_code_set = (
        len(codes) == FULL_CODE_COUNT and codes[:2] == EXPECTED_CODES and len(set(codes)) == FULL_CODE_COUNT
    )
    if not is_full_code_set:
        raise ValueError(f"decision codes must be {EXPECTED_CODES} or a full set of {FULL_CODE_COUNT} codes")

    return codes


def _validate_decision_metadata(raw: Mapping[str, object], requires_complete: bool) -> None:
    for key, expected in REQUIRED_DECISION_METADATA.items():
        if key not in raw:
            if requires_complete:
                raise ValueError(f"decision metadata must include {key}")
            continue

        if raw[key] != expected:
            raise ValueError(f"decision metadata {key} must be {expected!r}")


def load_decision_configuration(directory: Path) -> DecisionConfiguration:
    """Read and validate a local decision configuration."""
    path = directory / DECISION_CONFIGURATION_NAME
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read decision configuration: {path}") from error

    return parse_decision_configuration(raw)


def require_local_directory(directory: Path) -> Path:
    """Return an existing local model directory, rejecting invalid paths."""
    if not isinstance(directory, Path):
        raise ValueError("watcher directory must be a Path")

    resolved = directory.expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"local watcher directory does not exist: {directory}")

    return resolved


def validate_readout_shape(shape: tuple[int, ...]) -> None:
    """Reject readout weights whose shape is not the expected 255 by 1024."""
    if tuple(shape) != READOUT_WEIGHT_SHAPE:
        raise ValueError(f"readout weight must have shape {READOUT_WEIGHT_SHAPE}, got {tuple(shape)}")


def _load_local_modules() -> tuple[object, object]:
    try:
        import torch
        import transformers
    except ImportError as error:
        raise RuntimeError("local watcher needs torch and transformers installed") from error

    return torch, transformers


def _load_readout_weight(torch_module: object, directory: Path) -> object:
    try:
        from safetensors.torch import load_file
    except ImportError as error:
        raise RuntimeError("local watcher needs safetensors installed") from error

    path = directory / READOUT_NAME
    if not path.is_file():
        raise ValueError(f"missing readout weights: {path}")

    weights = load_file(str(path), device="cpu")
    weight = weights.get(READOUT_WEIGHT_KEY)
    if weight is None:
        raise ValueError(f"readout weights must contain key {READOUT_WEIGHT_KEY}")

    validate_readout_shape(tuple(weight.shape))
    if not bool(weight.is_floating_point()) or not bool(weight.isfinite().all()):
        raise ValueError("readout weight must contain finite floating point values")

    return weight[:2].to(dtype=torch_module.float32)


def _load_local_model(
    transformers_module: object,
    torch_module: object,
    directory: Path,
) -> tuple[object, object]:
    processor = transformers_module.AutoProcessor.from_pretrained(
        str(directory),
        local_files_only=True,
        trust_remote_code=False,
    )
    model = transformers_module.Qwen3_5Model.from_pretrained(
        str(directory),
        local_files_only=True,
        trust_remote_code=False,
        use_safetensors=True,
        attn_implementation="sdpa",
        dtype=torch_module.bfloat16,
        low_cpu_mem_usage=True,
    )
    model = model.to("cpu")
    model.eval()
    model.requires_grad_(False)
    return processor, model


def build_full_attention_mask(attention_mask: object) -> dict[str, object]:
    """Build the mask that lets full-attention layers see every present key."""
    present = attention_mask.bool()
    return {
        FULL_ATTENTION_KEY: present[:, None, None, :],
        LINEAR_ATTENTION_KEY: None,
    }


@dataclass(frozen=True)
class FrozenBackend:
    torch_module: object
    processor: object
    model: object
    readout_weight: object
    configuration: DecisionConfiguration

    def probability(self, text: str, images: tuple[Image.Image, ...]) -> float:
        """Return the calibrated probability that the rendered input is decision code B."""
        with self.torch_module.inference_mode():
            inputs = self.processor(text=[text], images=list(images), return_tensors="pt")
            position_ids = self._position_ids(inputs)
            model_inputs = dict(inputs)
            model_inputs["attention_mask"] = build_full_attention_mask(inputs["attention_mask"])
            output = self.model(use_cache=False, position_ids=position_ids, **model_inputs)
            return self._read_probability(output.last_hidden_state[0, -1])

    def _position_ids(self, inputs: Mapping[str, object]) -> object:
        input_ids = inputs["input_ids"]
        return self.model.compute_3d_position_ids(
            input_ids=input_ids,
            inputs_embeds=self.model.get_input_embeddings()(input_ids),
            image_grid_thw=inputs["image_grid_thw"],
            video_grid_thw=None,
            attention_mask=inputs["attention_mask"],
            mm_token_type_ids=inputs["mm_token_type_ids"],
            cache=None,
        )

    def _read_probability(self, hidden_state: object) -> float:
        logits = hidden_state.float() @ self.readout_weight.T / self.configuration.temperature
        probabilities = self.torch_module.softmax(logits, dim=-1)
        probability = float(probabilities[1].item())
        if not math.isfinite(probability):
            raise ValueError("watcher probability must be finite")

        return probability


class Watcher:
    def __init__(self, directory: Path) -> None:
        resolved = require_local_directory(directory)
        configuration = load_decision_configuration(resolved)
        torch_module, transformers_module = _load_local_modules()
        readout_weight = _load_readout_weight(torch_module, resolved)
        processor, model = _load_local_model(transformers_module, torch_module, resolved)
        self._backend = FrozenBackend(
            torch_module=torch_module,
            processor=processor,
            model=model,
            readout_weight=readout_weight,
            configuration=configuration,
        )

    def probability(self, text: str, images: tuple[Image.Image, ...]) -> float:
        """Return the calibrated probability that the rendered input is decision code B."""
        return self._backend.probability(text, images)
