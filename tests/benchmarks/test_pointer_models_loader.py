from __future__ import annotations

from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from benchmark.pointer_models_local import (
    LoadOptions,
    LocalTransformerLoader,
    TransformerPointerAnswerer,
    fit_to_side,
    require_local_directory,
)
from benchmark.pointer_models_profiles import profile_for

MODEL_B = "Hcompany/Holo-3.1-0.8B"


class FakeInputs(dict):
    def __init__(self, device_log: list[object]) -> None:
        super().__init__({"input_ids": SimpleNamespace(shape=(1, 2))})
        self.device_log = device_log

    def to(self, device: object) -> FakeInputs:
        self.device_log.append(device)
        return self


class FakeProcessor:
    def __init__(self, device_log: list[object]) -> None:
        self.chat_template = ""
        self.device_log = device_log
        self.messages = None
        self.arguments = None
        self.decoded_tokens = None

    def apply_chat_template(self, messages: object, **kwargs: object) -> FakeInputs:
        self.messages = messages
        self.arguments = kwargs
        return FakeInputs(self.device_log)

    def decode(self, tokens: object, skip_special_tokens: bool = True) -> str:
        self.decoded_tokens = tokens
        assert skip_special_tokens
        return "answer"


class FakeTorch:
    def __init__(self) -> None:
        self.float16 = "float16"
        self.float32 = "float32"
        self.backends = SimpleNamespace(mps=SimpleNamespace(is_available=lambda: False))
        self.cuda = SimpleNamespace(is_available=lambda: False)

    def no_grad(self) -> object:
        return nullcontext()


class FakeModel:
    def __init__(self) -> None:
        self.seen: dict[str, object] = {}

    def generate(self, **inputs: object) -> list[list[int]]:
        self.seen = inputs
        return [[9, 9, 1, 2]]


class FakeLoadedModel:
    def __init__(self) -> None:
        self.device = None
        self.evaluated = False

    def to(self, device: str) -> FakeLoadedModel:
        self.device = device
        return self

    def eval(self) -> FakeLoadedModel:
        self.evaluated = True
        return self


def test_local_transformer_loader_loads_only_from_the_local_directory_without_remote_code(tmp_path: Path) -> None:
    directory = tmp_path / "local-model"
    directory.mkdir()
    calls: list[tuple[str, str, dict[str, object]]] = []
    loaded = FakeLoadedModel()

    class FakeAutoModel:
        @staticmethod
        def from_pretrained(name: str, **kwargs: object) -> FakeLoadedModel:
            calls.append(("model", name, kwargs))
            return loaded

    class FakeAutoProcessor:
        @staticmethod
        def from_pretrained(name: str, **kwargs: object) -> object:
            calls.append(("processor", name, kwargs))
            return object()

    loader = LocalTransformerLoader(
        FakeTorch(),
        SimpleNamespace(AutoModelForImageTextToText=FakeAutoModel, AutoProcessor=FakeAutoProcessor),
    )
    profile = profile_for(MODEL_B)

    answerer = loader.load(directory, profile, LoadOptions())

    assert [(call[0], call[1]) for call in calls] == [
        ("processor", str(directory.resolve())),
        ("model", str(directory.resolve())),
    ]
    assert all(call[2]["local_files_only"] is True for call in calls)
    assert all(call[2]["trust_remote_code"] is False for call in calls)
    assert calls[1][2]["dtype"] == "float32"
    assert loaded.device == "cpu" and loaded.evaluated
    assert isinstance(answerer, TransformerPointerAnswerer)
    assert answerer.device == "cpu" and answerer.profile == profile


def test_local_transformer_loader_rejects_missing_or_non_directory_paths_before_loading(tmp_path: Path) -> None:
    file_path = tmp_path / "file.txt"
    file_path.write_text("x", encoding="utf-8")
    loader = LocalTransformerLoader(
        FakeTorch(),
        SimpleNamespace(AutoModelForImageTextToText=object, AutoProcessor=object),
    )

    for path in (tmp_path / "missing", file_path, ""):
        with pytest.raises(ValueError):
            loader.load(path, profile_for(MODEL_B), LoadOptions())

    assert require_local_directory(tmp_path) == tmp_path.resolve()


def test_transformer_pointer_answerer_uses_profile_prompt_side_and_generation_limit() -> None:
    device_log: list[object] = []
    processor = FakeProcessor(device_log)
    model = FakeModel()
    profile = profile_for(MODEL_B)
    options = LoadOptions(side=500, max_new_tokens=7)
    answerer = TransformerPointerAnswerer(
        processor=processor,
        model=model,
        torch=FakeTorch(),
        device="cpu",
        profile=profile,
        options=options,
    )

    answer = answerer.ask(Image.new("RGB", (2000, 1000)), "Save")

    assert answer == "answer"
    assert processor.messages[0]["content"][1]["text"] == profile.prompt.replace("{target}", "Save")
    assert processor.messages[0]["content"][0]["image"].size == (500, 250)
    assert processor.arguments["add_generation_prompt"] is True
    assert "enable_thinking" not in processor.arguments
    assert model.seen["max_new_tokens"] == 7
    assert model.seen["do_sample"] is False
    assert processor.decoded_tokens == [1, 2]
    assert device_log == ["cpu"]


def test_fit_to_side_keeps_small_pictures_and_scales_large_ones_proportionally() -> None:
    small = Image.new("RGB", (200, 100))
    large = Image.new("RGB", (2000, 1000))

    assert fit_to_side(small, 300) is small
    fitted = fit_to_side(large, 500)
    assert fitted.size == (500, 250)
