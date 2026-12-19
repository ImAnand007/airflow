# Training on a rented GPU

What is uploaded: `data/public/` only (built and audited by `python -m training.public`), plus
`train_lora.py`. Nothing else leaves the Mac.

On the machine (any image with PyTorch and CUDA):

```sh
pip install -q "transformers>=5" peft accelerate
python train_lora.py --data . --model Qwen/Qwen3-1.7B --out out --epochs 2
```

Back on the Mac, `out/adapter` is merged into the base model and converted to MLX:

```sh
python -m training.remote.to_mlx out/adapter adapters/selector-mlx
```
