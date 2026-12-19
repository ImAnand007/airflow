from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from PIL import Image

from benchmark.pointer_models_profiles import PointerProfile
from runtime.pointermodel import ask_without_thinking

DEFAULT_SIDE = 1024
DEFAULT_MAX_NEW_TOKENS = 32
DEFAULT_DEVICE = "auto"
DEVICE_CHOICES = ("auto", "mps", "cuda", "cpu")


@dataclass(frozen=True)
class LoadOptions:
    side: int = DEFAULT_SIDE
    max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS
    device: str = DEFAULT_DEVICE


class PointerAnswerer(Protocol):
    def ask(self, picture: Image.Image, target: str) -> str:
        """Return the raw answer of one model for a picture and target phrase."""
        ...


class AnswererLoader(Protocol):
    def load(self, directory: Path, profile: PointerProfile, options: LoadOptions) -> PointerAnswerer:
        """Load one pointer model from an explicit local directory."""
        ...


@dataclass(frozen=True)
class TransformerPointerAnswerer:
    processor: object
    model: object
    torch: object
    device: str
    profile: PointerProfile
    options: LoadOptions

    def ask(self, picture: Image.Image, target: str) -> str:
        """Ask the loaded model for the target and return its decoded answer."""
        inputs = self._inputs(self._messages(picture, target))
        prompt_length = inputs["input_ids"].shape[1]
        tokens = self._generate(inputs)[0][prompt_length:]

        return self.processor.decode(tokens, skip_special_tokens=True)

    def _messages(self, picture: Image.Image, target: str) -> list[dict[str, object]]:
        prepared = fit_to_side(picture, self.options.side)
        question = self.profile.prompt.replace("{target}", target)
        content = [{"type": "image", "image": prepared}, {"type": "text", "text": question}]

        return [{"role": "user", "content": content}]

    def _inputs(self, messages: list[dict[str, object]]) -> object:
        return self.processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt",
            **ask_without_thinking(self.processor),
        ).to(self.device)

    def _generate(self, inputs: object) -> object:
        with self.torch.no_grad():
            return self.model.generate(
                **inputs, max_new_tokens=self.options.max_new_tokens, do_sample=False,
            )


class LocalTransformerLoader:
    def __init__(self, torch_module: object, transformers_module: object) -> None:
        self._torch = torch_module
        self._transformers = transformers_module

    def load(self, directory: Path, profile: PointerProfile, options: LoadOptions) -> PointerAnswerer:
        """Load processor and model from a local directory with downloads and remote code off."""
        resolved = require_local_directory(directory)
        validate_load_options(options)
        device = _select_device(self._torch, options.device)
        dtype = _select_dtype(self._torch, device)
        processor = self._transformers.AutoProcessor.from_pretrained(
            str(resolved), local_files_only=True, trust_remote_code=False,
        )
        model = self._transformers.AutoModelForImageTextToText.from_pretrained(
            str(resolved), dtype=dtype, local_files_only=True, trust_remote_code=False,
        ).to(device).eval()

        return TransformerPointerAnswerer(processor, model, self._torch, device, profile, options)


def load_transformers_modules() -> tuple[object, object]:
    """Import torch and transformers lazily for the local model loader."""
    import torch
    import transformers

    return torch, transformers


def default_loader() -> LocalTransformerLoader:
    """Build the local transformer loader, reporting missing optional dependencies clearly."""
    try:
        torch_module, transformers_module = load_transformers_modules()
    except ImportError as error:
        raise RuntimeError("local pointer models need torch and transformers installed") from error
    return LocalTransformerLoader(torch_module, transformers_module)


def require_local_directory(directory: Path | str) -> Path:
    """Return an existing local model directory, refusing missing or non-directory paths."""
    if not isinstance(directory, (Path, str)) or not str(directory).strip():
        raise ValueError("a pointer model needs an explicit local directory")
    path = Path(directory).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"local pointer model directory does not exist: {directory}")
    return path


def validate_load_options(options: LoadOptions) -> None:
    """Reject non-positive counts or an unsupported device choice."""
    if isinstance(options.side, bool) or not isinstance(options.side, int) or options.side < 1:
        raise ValueError("side must be a positive integer")
    if (
        isinstance(options.max_new_tokens, bool)
        or not isinstance(options.max_new_tokens, int)
        or options.max_new_tokens < 1
    ):
        raise ValueError("max_new_tokens must be a positive integer")
    if options.device not in DEVICE_CHOICES:
        raise ValueError(f"device must be one of {DEVICE_CHOICES}")


def fit_to_side(picture: Image.Image, side: int) -> Image.Image:
    """Return a picture whose longest side is at most side, keeping its proportions."""
    width, height = picture.size
    longest = max(width, height)
    if longest <= side:
        return picture
    scale = side / longest
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    return picture.resize(size, Image.Resampling.LANCZOS)


def _select_device(torch_module: object, requested: str) -> str:
    if requested != "auto":
        return requested
    backends = getattr(torch_module, "backends", None)
    mps = getattr(backends, "mps", None)
    if mps is not None and mps.is_available():
        return "mps"
    cuda = getattr(torch_module, "cuda", None)
    if cuda is not None and cuda.is_available():
        return "cuda"
    return "cpu"


def _select_dtype(torch_module: object, device: str) -> object:
    if device in ("mps", "cuda"):
        return torch_module.float16
    return torch_module.float32
