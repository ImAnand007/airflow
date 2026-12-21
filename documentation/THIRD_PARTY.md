# Third-party assets

All third-party assets are used under permissive or open licenses: MIT, Apache 2.0, CC BY 4.0,
and the SIL Open Font License 1.1 for the bundled fonts.

## Code in this repository

| Asset | Where | License | Source |
|---|---|---|---|
| Accessibility reader | Vendored macOS adapter | MIT, © 2026 Sahil Mahendrakar | [Source and attribution](../NOTICE) |
| Earlybird streaming engine (`earlybird.py`, `engine.py`), unchanged | `vendor/earlybird/` | MIT, © 2026 Sahil Mahendrakar; includes the Moonshine MIT notice, © 2025 Useful Sensors, Inc. (dba Moonshine AI) | <https://github.com/sahilmahendrakar/earlybird> at `ac67d66` |

## Models downloaded at run time (not in this repository)

| Model | Used for | License | Source |
|---|---|---|---|
| Parakeet TDT 0.6B v3, MLX build | Default multilingual speech-to-text | CC BY 4.0 (NVIDIA) | <https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v3> |
| Parakeet TDT 0.6B v3, 8-bit pack (`models/stt`) | Freefall's 8-bit build of the model above | CC BY 4.0 (NVIDIA) | <https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3> |
| Earlybird-29M | Small English speech-to-text for the second hearing | MIT | <https://huggingface.co/sahilmahendrakar/Earlybird-29M> |
| Moonshine Streaming Tiny (Spanish) | Small Spanish speech-to-text for the second hearing | MIT (Moonshine AI) | <https://huggingface.co/moonshine-ai/moonshine-streaming-tiny-es> |
| Qwen3.5-2B, GGUF Q4_K_M | Local brain | Apache 2.0 (Alibaba Cloud) | <https://huggingface.co/unsloth/Qwen3.5-2B-GGUF> |
| Qwen3-0.6B, LoRA merged, 6-bit MLX | Local selector that picks the next element (`models/selector`, Freefall's own artifact) | Apache 2.0 (Alibaba Cloud) | <https://huggingface.co/Qwen/Qwen3-0.6B> |
| multilingual-e5-small, 8-bit pack | Prefilter encoder that ranks candidate elements (`models/prefilter`, Freefall's own artifact) | MIT (Microsoft) | <https://huggingface.co/intfloat/multilingual-e5-small> |
| Cohere Transcribe 2 Nano, MLX | Whole-sentence second hearing when torch is unavailable | Apache 2.0 (Cohere) | <https://huggingface.co/CohereLabs/cohere-transcribe-2.0-nano> |
| Whisper large-v3-turbo, MLX build | Last-resort second hearing, fetched on demand | MIT (OpenAI) | <https://huggingface.co/mlx-community/whisper-large-v3-turbo> |
| UI-Venus 1.5 2B | Default icon pointer (`runtime/vision.py`) | Apache 2.0 (Inclusion AI) | <https://huggingface.co/inclusionAI/UI-Venus-1.5-2B> |
| Holo 3.1 0.8B | Icon pointer selectable with `pointer_model`, and prompt used for pointer models with no entry | Apache 2.0 (H Company) | <https://huggingface.co/Hcompany/Holo-3.1-0.8B> |

The speech pack is built by `tools/scripts/pack_models.py` from the MLX build: the same Parakeet
TDT 0.6B v3 weights with its Linear layers in 8 bits, nothing else changed. It is a derivative of
Parakeet TDT 0.6B v3 by NVIDIA, redistributed under CC BY 4.0 with attribution: NVIDIA, Parakeet
TDT 0.6B v3, <https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3>.

## Libraries

Python dependencies declared in `pyproject.toml`: `numpy` (BSD-3), `soundfile` (BSD-3),
`sounddevice` (MIT), `safetensors` (Apache 2.0), `huggingface_hub` (Apache 2.0), `httpx` (BSD-3),
PyYAML (MIT), Pillow (HPND), `mlx` (MIT), `mlx-audio` (MIT), `parakeet-mlx` (Apache 2.0),
`mlx-whisper` (MIT), `mlx-lm` (MIT), PyObjC (MIT), PyTorch (BSD-3), `torchvision` (BSD-3),
Transformers (Apache 2.0), `peft` (Apache 2.0), `jiwer` (Apache 2.0), `pytest` (MIT), and
`dmgbuild` (MIT). The local brain runs on llama.cpp (MIT).

## Services

Cloud planners are optional and off by default. When enabled, requests carry screen text and, only
when looking is enabled, a screenshot. See [PRIVACY.md](PRIVACY.md) for details.

| Service | Role |
|---|---|
| OpenRouter | Default cloud planner, using DeepSeek V4.1 Flash 1214 |
| Anthropic Claude | Optional cloud planner through the Claude Code CLI |
| OpenAI ChatGPT | Optional cloud planner through the Codex CLI |
| Google Gemini | Optional cloud planner through the Gemini API |
| Vercel AI Gateway | Optional cloud planner through the AI Gateway API |

## Evaluated and not used

| Asset | Reason |
|---|---|
| Liquid `d1-2B` / `LFM3-VL-2B` | LFM Open License v1.0: commercial use limited to entities under US$10M revenue |
| Non-streaming `moonshine-tiny-<lang>` models | `license: other` |
| Holo4-27B, AgentNet | Non-commercial license |

## Fonts

- Figtree (variable), Copyright 2022 The Figtree Project Authors, under the SIL Open Font License
  1.1: `clients/macos/Resources/Fonts/Figtree-Variable.ttf`, notice at
  `clients/macos/Resources/Fonts/Figtree-OFL.txt`, and
  `media/onboarding/assets/fonts/Figtree-Variable.ttf`, notice at
  `media/onboarding/assets/fonts/Figtree-OFL.txt`. <https://github.com/erikdkennedy/figtree>
- Anton, Copyright 2020 The Anton Project Authors, under the SIL Open Font License 1.1:
  `site/public/fonts/anton.woff2`, notice at `site/public/fonts/Anton-OFL.txt`.
  <https://github.com/googlefonts/AntonFont.git>
- Recursive Mono, Copyright 2019 The Recursive Project Authors, under the SIL Open Font License
  1.1: `site/public/fonts/recursive-mono.woff2`, notice at `site/public/fonts/Recursive-OFL.txt`.
  <https://github.com/arrowtype/recursive>

## Assets in the macOS client

- Provider logos, from LobeHub icons, MIT, © 2023 LobeHub:
  `clients/macos/Resources/Providers/`, notice at `clients/macos/Resources/Providers/LICENSE`.
  <https://github.com/lobehub/lobe-icons>
- The llama.cpp app icon, MIT, © 2023-2026 The ggml authors, is bundled unchanged as
  `clients/macos/Resources/Providers/llamacpp-color.png`. The license is in
  `clients/macos/Resources/Providers/LICENSE-llamacpp`.
  <https://github.com/ggml-org/llama.cpp/tree/50283ac0e2d0eb3ff3b7b12cbf24cb46ffad9abb/ui/apps/chat/tests/stories/brand/assets/files/native/windows>
