#!/usr/bin/env bash
# One-time environment setup on a fresh vast.ai / RunPod / Lambda Labs GPU instance.
#
# Assumes:
#   - Ubuntu/Debian base image with NVIDIA drivers + CUDA preinstalled
#   - Python 3.10+ available
#   - This script lives at /workspace/ai_psrag/training/setup_vast.sh
#
# Usage:
#   bash setup_vast.sh
#   bash setup_vast.sh --no-prefetch     # skip the base-model download
#
# After setup:
#   1. Upload data/train.jsonl + data/valid.jsonl (rsync or scp)
#   2. tmux new -s train     # so disconnects don't kill the run
#   3. python train_gpu.py
#   4. Ctrl-b d              # detach; reattach with tmux a -t train

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PREFETCH=1
for arg in "$@"; do
  case "$arg" in
    --no-prefetch) PREFETCH=0 ;;
  esac
done

echo "==> Workspace: $HERE"
mkdir -p "$HERE/data" "$HERE/adapters_gpu"

echo "==> System packages"
apt-get update -qq
apt-get install -y -qq tmux htop rsync git curl ninja-build

echo "==> Python deps"
python -m pip install --upgrade pip
pip install -r "$HERE/requirements_gpu.txt"

echo "==> Flash Attention 2 (needs torch present, so installed separately)"
pip install flash-attn>=2.6.0 --no-build-isolation

echo "==> Enable fast Hugging Face downloads"
export HF_HUB_ENABLE_HF_TRANSFER=1
echo 'export HF_HUB_ENABLE_HF_TRANSFER=1' >> ~/.bashrc
echo 'export HF_HOME=/workspace/hf_cache' >> ~/.bashrc

echo "==> GPU sanity check"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

if [ "$PREFETCH" = "1" ]; then
  MODEL_ID="${MODEL_ID:-Qwen/Qwen3.6-35B-A3B-Instruct}"
  echo "==> Pre-downloading base model: $MODEL_ID (~18-25 GB, runs in background to save first-training-step latency)"
  HF_HUB_ENABLE_HF_TRANSFER=1 python - <<EOF
from huggingface_hub import snapshot_download
snapshot_download(
    "$MODEL_ID",
    cache_dir="/workspace/hf_cache",
    allow_patterns=["*.safetensors", "*.json", "tokenizer.*", "*.txt"],
)
print("Base model cached.")
EOF
fi

cat <<NEXT

==================================================================
  Setup complete.

  Next:
    1. Upload your prepared data:
         rsync -avz local/ai_psrag/training/data/ <instance>:$HERE/data/

    2. Start training inside tmux:
         tmux new -s train
         cd $HERE
         python train_gpu.py

       Detach with Ctrl-b d. Reattach with: tmux a -t train

    3. When done, pull adapters back to local:
         rsync -avz <instance>:$HERE/adapters_gpu/ ./adapters_gpu/

    4. On local Mac, fuse adapters with base model:
         python ai_psrag/training/finetune.py --fuse  (or your existing flow)
==================================================================
NEXT