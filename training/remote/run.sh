#!/bin/sh
# Everything the rented machine does, in two steps so the first can run while the data uploads.
#   sh run.sh setup    install what the image lacks and fetch the base model
# 11,000 padded tokens a batch stay far from the limit of an 80 GB card without checkpointing; 22,000 ran out of it.
#   sh run.sh train    train within a time budget, then evaluate. Logs: pip.log, train.log.
cd /workspace/frx
if [ "$1" = "setup" ]; then
  pip install -q --break-system-packages "transformers>=5" peft accelerate > pip.log 2>&1
  pip uninstall -y -q --break-system-packages kernels >> pip.log 2>&1
  USE_HUB_KERNELS=0 python -c "from transformers import AutoModelForCausalLM, AutoTokenizer; AutoTokenizer.from_pretrained('Qwen/Qwen3-1.7B'); AutoModelForCausalLM.from_pretrained('Qwen/Qwen3-1.7B')" >> pip.log 2>&1
  echo "SETUP exit=$?" >> pip.log
else
  USE_HUB_KERNELS=0 python -u train_lora.py --data . --model Qwen/Qwen3-1.7B --out out --epochs 2 --max-len 1024 \
    --batch 48 --token-budget 11000 --no-checkpointing --max-minutes "${MAX_MINUTES:-80}" --eval-limit 600 > train.log 2>&1
  echo "FINISHED exit=$?" >> train.log
fi
