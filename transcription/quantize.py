from __future__ import annotations

QUANTIZATION_GROUP_SIZE = 64


def is_quantizable_linear(path: str, module) -> bool:
    """Whether a module is a Linear layer whose input size a quantization group divides."""
    import mlx.nn as nn
    return isinstance(module, nn.Linear) and module.weight.shape[-1] % QUANTIZATION_GROUP_SIZE == 0


def quantize_model(model, bits: int, evaluate: bool = True) -> None:
    """Quantize the model's Linear layers in place; 0 keeps the published weights. A loader that
    puts its own weights in afterwards skips the evaluation: what it computes here is thrown
    away, and forcing it costs about 0.3 s on the 0.6B model."""
    if bits <= 0:
        return
    import mlx.core as mx
    import mlx.nn as nn
    nn.quantize(model, group_size=QUANTIZATION_GROUP_SIZE, bits=bits,
                class_predicate=is_quantizable_linear)
    if evaluate:
        mx.eval(model.parameters())
