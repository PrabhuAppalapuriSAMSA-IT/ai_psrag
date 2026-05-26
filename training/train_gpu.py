"""PSRAG fine-tuning on CUDA GPUs (RTX PRO 6000, A100, H100).

Trains Qwen3.6-35B-A3B (MoE) with LoRA on the splitter-prepared training data.
Sized for ~96 GB VRAM single GPU; reduce batch_size/seq_length for smaller cards.

Workflow on vast.ai:
  1. bash setup_vast.sh                        # one-time deps + base model
  2. Upload training/data/train.jsonl + valid.jsonl
  3. python train_gpu.py                       # splits + trains, saves LoRA
  4. rsync the adapter dir back to local
  5. Fuse + register via finetune.py --fuse on local Mac

Resume is automatic: if checkpoints exist in --output, trainer picks up where it stopped.
"""

import os
import sys
import argparse
import logging
from pathlib import Path

import torch
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    EarlyStoppingCallback,
)
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from trl import SFTTrainer, SFTConfig
from datasets import load_dataset

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)


# ── Profile sized for RTX PRO 6000 (96 GB) ─────────────────────────────────
PROFILE = {
    "model":              "Qwen/Qwen3.6-35B-A3B-Instruct",  # verify exact HF id
    "max_seq_length":     4096,
    "batch_size":         4,        # per device
    "grad_accum":         4,        # effective batch = 16
    "learning_rate":      2e-5,
    "num_epochs":         2,
    "lora_rank":          64,
    "lora_alpha":         64,
    "lora_dropout":       0.05,
    "warmup_steps":       100,
    "save_steps":         200,
    "eval_steps":         200,
    "logging_steps":      10,
    "early_stop_patience": 5,
    "early_stop_threshold": 0.001,
}


def prepare_data(base_dir: Path, max_tokens: int = 1500):
    """Run the splitter on raw train.jsonl/valid.jsonl if cleaned files are missing.

    Imports the splitter from finetune.py — same logic that produces the local
    train_sanitized.jsonl is reused here, so cloud + local stay in sync."""
    data = base_dir / "data"
    train_raw, valid_raw = data / "train.jsonl", data / "valid.jsonl"
    train_clean, valid_clean = data / "train_sanitized.jsonl", data / "valid_sanitized.jsonl"

    if train_clean.exists() and valid_clean.exists():
        log.info("Using existing %s (%d lines)", train_clean.name,
                 sum(1 for _ in train_clean.open()))
        return train_clean, valid_clean

    if not train_raw.exists() or not valid_raw.exists():
        sys.exit(f"Missing train.jsonl/valid.jsonl in {data}. Upload them first.")

    sys.path.insert(0, str(base_dir))
    from finetune import sanitize_lengths  # noqa: WPS433
    log.info("Running splitter on raw data (max_tokens=%d)", max_tokens)
    sanitize_lengths(train_raw, train_clean, max_tokens=max_tokens)
    sanitize_lengths(valid_raw, valid_clean, max_tokens=max_tokens)
    return train_clean, valid_clean


def load_model_and_tokenizer(model_id: str):
    bnb = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    log.info("Loading %s in 4-bit + FlashAttention 2", model_id)
    model = AutoModelForCausalLM.from_pretrained(
        model_id,
        quantization_config=bnb,
        torch_dtype=torch.bfloat16,
        attn_implementation="flash_attention_2",
        device_map="auto",
        trust_remote_code=True,
    )
    model = prepare_model_for_kbit_training(model)
    return model, tokenizer


def apply_lora(model):
    """LoRA on attention + FFN. Router/expert weights are intentionally skipped —
    target_modules below catch the standard dense layers and the FFN inside each
    MoE expert. Add 'gate' to target_modules if you also want router adaptation."""
    cfg = LoraConfig(
        r=PROFILE["lora_rank"],
        lora_alpha=PROFILE["lora_alpha"],
        lora_dropout=PROFILE["lora_dropout"],
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=[
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
        ],
    )
    model = get_peft_model(model, cfg)
    model.print_trainable_parameters()
    return model


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-dir", default=str(Path(__file__).parent),
                   help="Training root (default: this file's directory)")
    p.add_argument("--model", default=PROFILE["model"])
    p.add_argument("--output", default=None,
                   help="Adapter output dir (default: <base>/adapters_gpu)")
    p.add_argument("--max-tokens", type=int, default=1500,
                   help="Splitter threshold for long-sample handling")
    p.add_argument("--max-seq-length", type=int, default=PROFILE["max_seq_length"])
    p.add_argument("--batch-size", type=int, default=PROFILE["batch_size"])
    args = p.parse_args()

    base_dir = Path(args.base_dir).resolve()
    output = Path(args.output) if args.output else base_dir / "adapters_gpu"
    output.mkdir(parents=True, exist_ok=True)

    # Data prep
    train_file, valid_file = prepare_data(base_dir, max_tokens=args.max_tokens)
    train_ds = load_dataset("json", data_files=str(train_file), split="train")
    valid_ds = load_dataset("json", data_files=str(valid_file), split="train")
    log.info("Dataset: %d train / %d valid", len(train_ds), len(valid_ds))

    # Model + LoRA
    model, tokenizer = load_model_and_tokenizer(args.model)
    model = apply_lora(model)

    # Trainer config
    cfg = SFTConfig(
        output_dir=str(output),
        num_train_epochs=PROFILE["num_epochs"],
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=PROFILE["grad_accum"],
        learning_rate=PROFILE["learning_rate"],
        warmup_steps=PROFILE["warmup_steps"],
        logging_steps=PROFILE["logging_steps"],
        save_steps=PROFILE["save_steps"],
        eval_steps=PROFILE["eval_steps"],
        save_strategy="steps",
        eval_strategy="steps",
        save_total_limit=3,
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        bf16=True,
        gradient_checkpointing=False,   # 96 GB has headroom; turn on for 48 GB
        dataset_text_field="text",
        max_seq_length=args.max_seq_length,
        packing=True,   # pack short samples into max_seq_length rows — ~2x faster on this dataset
        report_to="tensorboard",
        ddp_find_unused_parameters=False,
    )

    trainer = SFTTrainer(
        model=model,
        args=cfg,
        train_dataset=train_ds,
        eval_dataset=valid_ds,
        tokenizer=tokenizer,
        callbacks=[EarlyStoppingCallback(
            early_stopping_patience=PROFILE["early_stop_patience"],
            early_stopping_threshold=PROFILE["early_stop_threshold"],
        )],
    )

    # Auto-resume if checkpoint-* dirs exist in output
    resume = any(output.glob("checkpoint-*"))
    log.info("Starting training (resume=%s)", resume)
    trainer.train(resume_from_checkpoint=resume)

    log.info("Saving final LoRA adapters to %s", output)
    trainer.model.save_pretrained(output)
    tokenizer.save_pretrained(output)

    size_mb = sum(f.stat().st_size for f in output.rglob("*") if f.is_file()) / 1024**2
    log.info("Done. Adapter dir size: %.1f MB", size_mb)
    log.info("Sync back to local with:")
    log.info("  rsync -avz <instance>:%s/ ./adapters_gpu/", output)


if __name__ == "__main__":
    main()