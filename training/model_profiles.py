"""
Archived Model Profiles
=======================
These profiles are no longer used in finetune.py but kept here for reference
in case a different base model is needed in the future.

To re-activate a profile, copy it into the MODEL_PROFILES dict in finetune.py.
"""

ARCHIVED_PROFILES = {
    # 7B — fastest, lowest RAM (~4.5 GB weights).
    # Good for pipeline testing, not suitable for deep Odoo reasoning.
    "fast": {
        "model": "mlx-community/Qwen2.5-Coder-7B-Instruct-4bit",
        "iters": 800,
        "batch_size": 1,
        "grad_accum": 8,
        "lora_layers": 16,
        "lora_rank": 16,
        "learning_rate": 1e-4,
        "max_seq_length": 4096,
        "desc": "Fastest / lowest RAM (7B, ~4.5 GB)",
    },
    # 14B — balanced quality/speed.
    # ~9 GB weights, strong instruction following, handles Odoo ORM patterns well.
    "balanced": {
        "model": "mlx-community/Qwen2.5-14B-Instruct-4bit",
        "iters": 1200,
        "batch_size": 1,
        "grad_accum": 8,
        "lora_layers": 20,
        "lora_rank": 32,
        "learning_rate": 5e-5,
        "max_seq_length": 4096,
        "desc": "Balanced quality/speed (14B, ~9 GB)",
    },
    # 32B — best reasoning for complex multi-step Odoo problems.
    # ~18 GB weights, fits in 48 GB with room for 8K+ context.
    "complex": {
        "model": "mlx-community/Qwen2.5-32B-Instruct-4bit",
        "iters": 1500,
        "batch_size": 1,
        "grad_accum": 8,
        "lora_layers": 24,
        "lora_rank": 32,
        "learning_rate": 5e-5,
        "max_seq_length": 4096,
        "desc": "Best reasoning for complex Odoo logic (32B, ~18 GB)",
    },
    # Qwen3 8B — faster inference than Qwen2.5, good for remote 16 GB server.
    "qwen3-8b": {
        "model": "mlx-community/Qwen3-8B-4bit",
        "iters": 800,
        "batch_size": 1,
        "grad_accum": 8,
        "lora_layers": 16,
        "lora_rank": 16,
        "learning_rate": 1e-4,
        "max_seq_length": 4096,
        "desc": "Qwen3 8B — fast, good for remote 16 GB server",
    },
}