
"""
MLX LoRA Fine-Tuning — Odoo 19.0 (PSRAG Version)
==============================================
Trains a local model on your PSRAG and Odoo data using 
Parameter-Efficient Fine-Tuning (LoRA) on Apple Silicon.
"""

import subprocess
import sys
import argparse
import shutil
import json
import re
import random
import gc
import os
from pathlib import Path

BASE        = Path("/Users/admin/PycharmProjects/19.0")
TRAINING    = BASE / "ai_psrag/training"
DATA_DIR    = TRAINING / "data"
ADAPTER_DIR = TRAINING / "adapters"
MODEL_DIR   = TRAINING / "models"

ADAPTER_DIR.mkdir(parents=True, exist_ok=True)
MODEL_DIR.mkdir(parents=True, exist_ok=True)

# ── Active profile ────────────────────────────────────────
# Archived profiles are in model_profiles.py
MODEL_PROFILES = {
    "qwen3.6-27b": {
        "model": "mlx-community/Qwen3.6-27B-4bit",
        "iters": 1500,
        "max_iters": 10000,
        "batch_size": 1,
        "grad_accum": 16,
        "save_every": 40,
        "lora_layers": 28,
        "lora_rank": 32,
        "learning_rate": 3e-5,
        "max_seq_length": 1800,
        "desc": "Qwen3.6 27B active production profile",
    },
}

FUSED_NAME    = "psrag-assistant"
MODEL_VERSION = "v3.0.0"

def run(cmd, **kwargs):
    """Executes a shell command and prints it."""
    print(f"\n$ {' '.join(cmd)}\n")
    result = subprocess.run(cmd, **kwargs)
    if result.returncode != 0:
        sys.exit(f"Command failed: {' '.join(cmd)}")
    return result

def run_and_capture(cmd, env=None):
    """Run a command, stream output to stdout, and return the full output string."""
    print(f"\n$ {' '.join(cmd)}\n")
    lines = []
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    for line in process.stdout:
        print(line, end='', flush=True)
        lines.append(line)
    process.wait()
    if process.returncode != 0:
        sys.exit(f"Command failed: {' '.join(cmd)}")
    return ''.join(lines)

def parse_val_loss(output):
    """Extract the last validation loss from mlx_lm output. Returns None if not found or NaN."""
    matches = re.findall(r'Val loss ([\d.]+|nan)', output, re.IGNORECASE)
    for m in reversed(matches):
        try:
            v = float(m)
            if v == v:  # NaN check
                return v
        except ValueError:
            pass
    return None

def check_data():
    """Verifies that training data exists and handles final merging."""
    # Prioritize merged data if merge_data.py was run
    train_final = DATA_DIR / "train_final.jsonl"
    valid_final = DATA_DIR / "valid_final.jsonl"
    
    if train_final.exists() and valid_final.exists():
        print("  Using merged dataset (train_final.jsonl)")
        # MLX expects train.jsonl/valid.jsonl, so we copy them
        shutil.copy(train_final, DATA_DIR / "train.jsonl")
        shutil.copy(valid_final, DATA_DIR / "valid.jsonl")

    train = DATA_DIR / "train.jsonl"
    valid = DATA_DIR / "valid.jsonl"
    
    if not train.exists() or not valid.exists():
        sys.exit(
            "Training data missing.\n"
            "Please run the extraction first:\n"
            "  python3 ai_psrag/training/extract_training_data.py\n"
            "  python3 ai_psrag/training/extract_odoo_data.py"
        )
    
    train_count = sum(1 for _ in open(train))
    valid_count = sum(1 for _ in open(valid))
    print(f"Dataset: {train_count} Train / {valid_count} Valid pairs")
    return train_count

def _archive_adapters(profile_name):
    """
    Archive the current adapters.safetensors + training_state.json before
    a new training run overwrites them. The backup_iter_* subdirectories
    are already safe; only the live root files need archiving.

    Archive goes to: training/adapters/archive/psrag-qwen2.5-14b-instruct-4bit-iter1200-20260508-1423/
    """
    from datetime import datetime
    import re

    adapter_file  = ADAPTER_DIR / "adapters.safetensors"
    state_file    = ADAPTER_DIR / "training_state.json"
    lora_cfg      = ADAPTER_DIR / "lora_config.yaml"
    adapter_cfg   = ADAPTER_DIR / "adapter_config.json"

    # Nothing to archive if no trained weights exist yet
    if not adapter_file.exists():
        return

    # Build archive name from existing state
    existing_state = {}
    if state_file.exists():
        try:
            existing_state = json.loads(state_file.read_text())
        except Exception:
            pass

    iters_done = existing_state.get("completed", 0)
    base_model = existing_state.get("base_model", profile_name)
    # Extract "qwen2.5-14b-instruct-4bit" from "mlx-community/Qwen2.5-14B-Instruct-4bit"
    model_slug = base_model.split("/")[-1].lower()
    date_tag = datetime.now().strftime("%Y%m%d-%H%M")
    archive_name = f"psrag-{model_slug}-iter{iters_done}-{date_tag}"

    archive_dir = ADAPTER_DIR / "archive" / archive_name
    archive_dir.mkdir(parents=True, exist_ok=True)

    for src in [adapter_file, state_file, lora_cfg, adapter_cfg]:
        if src.exists():
            shutil.copy2(src, archive_dir / src.name)

    print(f"\n  [ARCHIVE] Existing adapters saved to:")
    print(f"            adapters/archive/{archive_name}/")
    print(f"            ({iters_done} iterations, {adapter_file.stat().st_size // 1024 // 1024} MB)")


def _split_by_sections(asst_content):
    """Split assistant content by REASONING:/IMPLEMENTATION:/PITFALLS:/VERIFICATION:
    headers. Returns [(section_name, content), ...] or None if <2 sections found."""
    SECTIONS = ["REASONING:", "IMPLEMENTATION:", "PITFALLS:", "VERIFICATION:"]
    positions = []
    for sec in SECTIONS:
        pos = asst_content.find(sec)
        if pos != -1:
            positions.append((pos, sec))
    if len(positions) < 2:
        return None
    positions.sort()
    parts = []
    for i, (pos, sec) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(asst_content)
        # Attach any preamble before the first section to the first split
        start = 0 if i == 0 else pos
        parts.append((sec.rstrip(":"), asst_content[start:end].strip()))
    return parts


def _split_by_code_defs(asst_content):
    """Split a fenced ```python``` block at top-level def/class boundaries.
    Returns [(name, code_block), ...] or None if <2 definitions."""
    fence = re.search(r"```python\n(.*?)```", asst_content, re.DOTALL)
    if not fence:
        return None
    code = fence.group(1)
    pattern = re.compile(r"^(?:class\s+(\w+)|def\s+(\w+))", re.MULTILINE)
    matches = list(pattern.finditer(code))
    if len(matches) < 2:
        return None
    parts = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(code)
        block = code[start:end].rstrip()
        name = m.group(1) or m.group(2)
        parts.append((name, block))
    return parts


def _split_by_rst_headings(asst_content):
    """Split RST-style documentation at top-level headings (=== underlines).
    Returns [(heading, content), ...] or None if <2 headings."""
    pattern = re.compile(r"^([^\n]+)\n(=+)\s*$", re.MULTILINE)
    matches = list(pattern.finditer(asst_content))
    if len(matches) < 2:
        return None
    parts = []
    first_start = matches[0].start()
    if first_start > 200:
        parts.append(("Introduction", asst_content[:first_start].strip()))
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(asst_content)
        heading = m.group(1).strip()
        parts.append((heading, asst_content[start:end].strip()))
    return parts


def _split_by_md_headings(asst_content, level):
    """Split at markdown headings of a given level (## or ###).
    Returns [(heading_text, section_content), ...] or None if <2 headings."""
    marker = "#" * level
    # Heading line: starts with marker, then space, then text; must be at line start
    pattern = re.compile(rf"^{marker}\s+(.+?)\s*$", re.MULTILINE)
    matches = list(pattern.finditer(asst_content))
    if len(matches) < 2:
        return None
    parts = []
    if matches[0].start() > 200:
        parts.append(("Introduction", asst_content[: matches[0].start()].strip()))
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(asst_content)
        parts.append((m.group(1).strip(), asst_content[start:end].strip()))
    return parts


def _split_by_rst_subheadings(asst_content):
    """Split at RST `Title\\n----` style level-2 headings."""
    pattern = re.compile(r"^([^\n]+)\n(-{3,})\s*$", re.MULTILINE)
    matches = list(pattern.finditer(asst_content))
    if len(matches) < 2:
        return None
    parts = []
    if matches[0].start() > 200:
        parts.append(("Introduction", asst_content[: matches[0].start()].strip()))
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(asst_content)
        parts.append((m.group(1).strip(), asst_content[start:end].strip()))
    return parts


def _split_by_xml_top_elements(asst_content):
    """Split at top-level <record id=...> or <template id=...> elements."""
    pattern = re.compile(r'^\s{0,4}<(record|template)\s+id="([^"]+)"', re.MULTILINE)
    matches = list(pattern.finditer(asst_content))
    if len(matches) < 2:
        return None
    parts = []
    if matches[0].start() > 200:
        parts.append(("preamble", asst_content[: matches[0].start()].strip()))
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(asst_content)
        parts.append((m.group(2), asst_content[start:end].strip()))
    return parts


def _split_by_code_fences(asst_content):
    """For mixed prose+code content with multiple ```...``` blocks, split such
    that each part contains one complete fence plus its leading prose."""
    fence_pattern = re.compile(r"```\w*\n.*?\n```", re.DOTALL)
    fences = list(fence_pattern.finditer(asst_content))
    if len(fences) < 2:
        return None
    parts = []
    last_end = 0
    for i, m in enumerate(fences):
        chunk = asst_content[last_end : m.end()].strip()
        if chunk:
            prose_lines = [
                l.strip()
                for l in asst_content[last_end : m.start()].strip().split("\n")
                if l.strip()
            ]
            heading = prose_lines[-1][:80] if prose_lines else f"block {i + 1}"
            parts.append((heading, chunk))
        last_end = m.end()
    # Trailing prose after the last fence gets appended to the last part
    if last_end < len(asst_content):
        tail = asst_content[last_end:].strip()
        if tail and parts:
            parts[-1] = (parts[-1][0], parts[-1][1] + "\n" + tail)
    return parts if len(parts) >= 2 else None


def _split_class_methods(asst_content):
    """If the content contains a `class X:` with multiple indented `def` methods,
    split each method into its own sample, prefixing the class header for context.
    Works for both fenced and unfenced content."""
    # Strip a leading ```python ... ``` fence if present
    fence_m = re.search(r"```python\n(.*?)```", asst_content, re.DOTALL)
    body = fence_m.group(1) if fence_m else asst_content

    class_m = re.search(r"^class\s+(\w+)[^\n]*:\s*$", body, re.MULTILINE)
    if not class_m:
        return None

    class_name = class_m.group(1)
    class_header = class_m.group(0)
    class_body_start = class_m.end()

    # Indented (4-space or tab) `def` lines below the class header
    method_pattern = re.compile(r"^(?: {4}|\t)def\s+(\w+)", re.MULTILINE)
    methods = list(method_pattern.finditer(body[class_body_start:]))
    if len(methods) < 2:
        return None

    parts = []
    for i, m in enumerate(methods):
        start = class_body_start + m.start()
        end = (
            class_body_start + methods[i + 1].start()
            if i + 1 < len(methods)
            else len(body)
        )
        method_block = body[start:end].rstrip()
        name = m.group(1)
        wrapped = f"{class_header}\n{method_block}"
        if fence_m:
            wrapped = f"```python\n{wrapped}\n```"
        parts.append((f"{class_name}.{name}", wrapped))
    return parts


def _split_by_top_level_defs_unfenced(asst_content):
    """Split bare Python source (no ```python fence) at top-level def/class.
    Used for IMPLEMENTATION sections that contain raw code without a fence.
    Returns [(name, code_block), ...] or None if <2 definitions."""
    pattern = re.compile(r"^(?:class\s+(\w+)|def\s+(\w+))", re.MULTILINE)
    matches = list(pattern.finditer(asst_content))
    if len(matches) < 2:
        return None
    parts = []
    # Preamble before the first def is attached to the first split
    for i, m in enumerate(matches):
        start = 0 if i == 0 else m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(asst_content)
        block = asst_content[start:end].rstrip()
        name = m.group(1) or m.group(2)
        parts.append((name, block))
    return parts


def split_long_sample(text, max_chars, _depth=0, _max_depth=3):
    """Split a long ChatML-format text sample into multiple shorter samples
    by detecting structure inside the assistant content. Each sub-sample
    gets the original user question with a focus hint appended.

    Recurses into still-long sub-samples up to _max_depth times so that, e.g.,
    a long IMPLEMENTATION section gets split further by code def boundaries.

    Returns a list of new text samples. If no split strategy applies,
    returns [text] unchanged."""
    if len(text) <= max_chars or _depth >= _max_depth:
        return [text]

    user_m = re.search(r"<\|im_start\|>user\n(.*?)<\|im_end\|>", text, re.DOTALL)
    asst_m = re.search(r"<\|im_start\|>assistant\n(.*?)<\|im_end\|>", text, re.DOTALL)
    if not (user_m and asst_m):
        return [text]

    user_q = user_m.group(1).strip()
    asst_content = asst_m.group(1).strip()

    splits = None

    # Strategy 1: REASONING/IMPLEMENTATION/PITFALLS/VERIFICATION sections
    sections = _split_by_sections(asst_content)
    if sections:
        splits = [
            f"<|im_start|>user\n{user_q}\n\nFocus on: {name}<|im_end|>\n"
            f"<|im_start|>assistant\n{content}<|im_end|>"
            for name, content in sections
        ]

    # Strategy 2: markdown ## headings
    if splits is None:
        md2 = _split_by_md_headings(asst_content, level=2)
        if md2:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nSection: {name}<|im_end|>\n"
                f"<|im_start|>assistant\n{content}<|im_end|>"
                for name, content in md2
            ]

    # Strategy 3: markdown ### headings
    if splits is None:
        md3 = _split_by_md_headings(asst_content, level=3)
        if md3:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nSection: {name}<|im_end|>\n"
                f"<|im_start|>assistant\n{content}<|im_end|>"
                for name, content in md3
            ]

    # Strategy 4: RST === level-1 headings
    if splits is None:
        rst1 = _split_by_rst_headings(asst_content)
        if rst1:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nSection: {name}<|im_end|>\n"
                f"<|im_start|>assistant\n{content}<|im_end|>"
                for name, content in rst1
            ]

    # Strategy 5: RST --- level-2 subheadings
    if splits is None:
        rst2 = _split_by_rst_subheadings(asst_content)
        if rst2:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nSection: {name}<|im_end|>\n"
                f"<|im_start|>assistant\n{content}<|im_end|>"
                for name, content in rst2
            ]

    # Strategy 6: top-level <record>/<template> XML elements
    if splits is None:
        xml_parts = _split_by_xml_top_elements(asst_content)
        if xml_parts:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nShow the `{name}` element.<|im_end|>\n"
                f"<|im_start|>assistant\n{content}<|im_end|>"
                for name, content in xml_parts
            ]

    # Strategy 7: top-level Python class/def in a fenced code block
    if splits is None:
        code_parts = _split_by_code_defs(asst_content)
        if code_parts:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nShow the `{name}` definition.<|im_end|>\n"
                f"<|im_start|>assistant\n```python\n{block}\n```<|im_end|>"
                for name, block in code_parts
            ]

    # Strategy 8: top-level def/class in bare (unfenced) source
    if splits is None:
        bare_parts = _split_by_top_level_defs_unfenced(asst_content)
        if bare_parts:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nShow the `{name}` definition.<|im_end|>\n"
                f"<|im_start|>assistant\n{block}<|im_end|>"
                for name, block in bare_parts
            ]

    # Strategy 9: multiple ```...``` code fences with prose between them
    if splits is None:
        fence_parts = _split_by_code_fences(asst_content)
        if fence_parts:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nPart: {name}<|im_end|>\n"
                f"<|im_start|>assistant\n{content}<|im_end|>"
                for name, content in fence_parts
            ]

    # Strategy 10: single class with multiple methods — split per method
    if splits is None:
        method_parts = _split_class_methods(asst_content)
        if method_parts:
            splits = [
                f"<|im_start|>user\n{user_q}\n\nShow the `{name}` method.<|im_end|>\n"
                f"<|im_start|>assistant\n{block}<|im_end|>"
                for name, block in method_parts
            ]

    if splits is None:
        return [text]

    # Recurse into any pieces that are still too long
    final = []
    for s in splits:
        if len(s) > max_chars:
            final.extend(split_long_sample(s, max_chars, _depth + 1, _max_depth))
        else:
            final.append(s)
    return final


def sanitize_lengths(input_path, output_path, max_tokens=1500):
    """Split long samples into multiple shorter sub-samples, keeping all content.
    Long originals are replaced by their splits in the output file.

    Returns the total output sample count."""
    if not input_path.exists():
        return 0

    max_chars = max_tokens * 3  # inverse of est_tokens = len(text) // 3
    in_total = 0
    out_total = 0
    split_count = 0
    irreducible = 0
    irreducible_max = 0

    with input_path.open() as fin, output_path.open("w") as fout:
        for line in fin:
            in_total += 1
            try:
                obj = json.loads(line)
            except Exception:
                fout.write(line)
                out_total += 1
                continue

            text = obj.get("text", "")
            if not text or len(text) <= max_chars:
                fout.write(line)
                out_total += 1
                continue

            splits = split_long_sample(text, max_chars)
            if len(splits) == 1:
                irreducible += 1
                if len(text) > irreducible_max:
                    irreducible_max = len(text)
                fout.write(line)
                out_total += 1
            else:
                split_count += 1
                for s in splits:
                    out_obj = dict(obj)
                    out_obj["text"] = s
                    fout.write(json.dumps(out_obj, ensure_ascii=False) + "\n")
                    out_total += 1

    print(f"  [SPLIT] {input_path.name} → {output_path.name}: "
          f"{in_total} in → {out_total} out "
          f"({split_count} long samples split, {irreducible} irreducible)")
    if irreducible:
        print(f"  [SPLIT] WARNING: {irreducible} samples could not be split "
              f"(max length: {irreducible_max} chars / ~{irreducible_max // 3} tokens). "
              f"May still cause OOM if they appear in a chunk.")
    return out_total


def finetune(profile_name):
    """Starts the MLX fine-tuning process using memory-safe chunks."""
    profile = MODEL_PROFILES[profile_name]
    base_model = profile["model"]

    print("\n" + "="*60)
    print(f" MLX LoRA Fine-Tuning PSRAG Assistant ({profile_name.upper()})")
    print("="*60)
    print(f" Base Model:  {base_model}")
    print(f" Focus:       {profile['desc']}")
    print(f" Hardware:    Apple M4 Pro / 48 GB")
    print(f" Parameters:  Rank={profile['lora_rank']}, LR={profile['learning_rate']}, Batch={profile['batch_size']}")
    print("="*60 + "\n")

    check_data()

    # Length-outlier removal (prevents OOM from long-sample regions).
    # Cached: only re-runs when train.jsonl is newer than train_sanitized.jsonl.
    train_raw   = DATA_DIR / "train.jsonl"
    valid_raw   = DATA_DIR / "valid.jsonl"
    train_clean = DATA_DIR / "train_sanitized.jsonl"
    valid_clean = DATA_DIR / "valid_sanitized.jsonl"
    needs_sanitize = (
        not train_clean.exists()
        or train_clean.stat().st_mtime < train_raw.stat().st_mtime
    )
    if needs_sanitize:
        print("\n  [SPLIT] Splitting long samples into shorter sub-samples (≤1500 tokens, keeps all content)...")
        n = sanitize_lengths(train_raw, train_clean, max_tokens=1500)
        sanitize_lengths(valid_raw, valid_clean, max_tokens=1500)
    else:
        n = sum(1 for _ in train_clean.open())
        print(f"  [SPLIT] Using cached split files ({n} samples)")

    total_target_iters = min(max(n * 2, profile["iters"]), profile.get("max_iters", 8000))
    chunk_size = profile.get("chunk_size", 40)

    state_file   = ADAPTER_DIR / "training_state.json"
    adapter_file = ADAPTER_DIR / "adapters.safetensors"

    # Detect whether this is a resume of the same model or a fresh run
    total_completed = 0
    existing_state = {}
    if state_file.exists():
        try:
            existing_state = json.loads(state_file.read_text())
            total_completed = existing_state.get("completed", 0)
        except Exception:
            pass

    prev_model = existing_state.get("base_model", "")
    is_resume  = adapter_file.exists() and (prev_model == base_model or not prev_model)
    is_new_run = adapter_file.exists() and prev_model and prev_model != base_model

    if is_new_run:
        print(f"  [DETECTED] Previous adapters were trained on: {prev_model}")
        print(f"  [DETECTED] New training target:               {base_model}")
        print(f"  These are different models — adapters cannot be reused.\n")
        _archive_adapters(profile_name)
        total_completed = 0
        # Remove stale state so training starts fresh
        for f in [adapter_file, state_file]:
            if f.exists():
                f.unlink()
    elif is_resume:
        print(f"  [RESUME] Continuing from iteration {total_completed} on {base_model}")
    else:
        print(f"  [FRESH] Starting new training run.")

    if not adapter_file.exists():
        total_completed = 0
        if state_file.exists():
            state_file.unlink()

    import time

    # Early stopping state
    patience       = 5      # chunks without improvement before stopping
    min_delta      = 0.001  # minimum improvement to reset patience
    best_val_loss  = existing_state.get("best_val_loss", float("inf"))
    no_improve     = existing_state.get("no_improve_chunks", 0)
    val_history    = existing_state.get("val_history", [])  # [(step, val_loss), ...]

    # Epoch-aware data slicing for full dataset coverage
    train_file  = train_clean
    valid_file  = valid_clean
    save_every        = profile.get("save_every", 30)
    samples_per_chunk = save_every * profile["grad_accum"] * profile["batch_size"]
    epoch_num      = existing_state.get("epoch_num", 0)
    epoch_position = existing_state.get("epoch_position", 0)

    # Build byte-offset index once so chunks can seek directly to any line
    offset_cache = DATA_DIR / "train.offsets.json"
    if not offset_cache.exists() or offset_cache.stat().st_mtime < train_file.stat().st_mtime:
        print("  [INDEX] Building line offset index for train.jsonl...")
        offsets = []
        with train_file.open("rb") as f:
            while True:
                offsets.append(f.tell())
                if not f.readline():
                    offsets.pop()  # remove sentinel past EOF
                    break
        offset_cache.write_text(json.dumps(offsets))
        print(f"  [INDEX] Indexed {len(offsets)} lines.")
    else:
        offsets = json.loads(offset_cache.read_text())
    n_train = len(offsets)

    chunk_data_dir = DATA_DIR.parent / "data_chunk"
    chunk_data_dir.mkdir(exist_ok=True)
    shutil.copy(valid_file, chunk_data_dir / "valid.jsonl")

    chunks_per_epoch = n_train // samples_per_chunk
    print(f"  [DATA] {n_train} training samples | {samples_per_chunk} samples/chunk | ~{chunks_per_epoch} chunks/epoch")
    print(f"  [DATA] Resuming at epoch {epoch_num}, position {epoch_position}/{n_train}")

    while total_completed < total_target_iters:
        remaining_iters = total_target_iters - total_completed
        iters_to_run = min(save_every, remaining_iters)
        
        print(f"\n" + "-"*50)
        print(f"[PROGRESS] Total steps completed so far: {total_completed} / {total_target_iters}")
        print(f"[CHUNK] Starting memory-safe training chunk of {iters_to_run} steps...")
        print("-" * 50)

        # Backup old numbered checkpoints if resuming
        if adapter_file.exists():
            # Use the global total to name the backup folder so it's easy to find later
            backup_dir = ADAPTER_DIR / f"backup_iter_{total_completed}"
            backup_dir.mkdir(exist_ok=True)
            backed_up = False
            for f in ADAPTER_DIR.glob("*_adapters.safetensors"):
                # Rename the file itself to reflect the global count
                new_file_name = f"{total_completed:07d}_adapters.safetensors"
                shutil.move(str(f), str(backup_dir / new_file_name))
                backed_up = True
            if backed_up:
                print(f"  [INFO] Previous checkpoints backed up to: {backup_dir.name}/{new_file_name}")
            else:
                try:
                    backup_dir.rmdir()
                except OSError:
                    pass # Directory already existed and wasn't empty, leave it alone
                
        # Resume from mid-chunk numbered checkpoint if adapters.safetensors is missing
        resume_file = adapter_file
        local_iters_done = 0
        if not adapter_file.exists():
            numbered = sorted(ADAPTER_DIR.glob("[0-9]*_adapters.safetensors"))
            if numbered:
                latest = numbered[-1]
                m = re.match(r'(\d+)_adapters\.safetensors', latest.name)
                if m:
                    local_iters_done = int(m.group(1))
                    resume_file = latest
                    total_completed += local_iters_done
                    iters_to_run = max(1, iters_to_run - local_iters_done)
                    print(f"  [RESUME] Mid-chunk checkpoint at local iter {local_iters_done} — running {iters_to_run} remaining iters")

        # Direct seek to epoch_position using pre-built offset index
        end_pos = epoch_position + samples_per_chunk
        chunk_items = []  # list of (line, estimated_tokens)
        with train_file.open("rb") as f:
            f.seek(offsets[epoch_position])
            for _ in range(min(samples_per_chunk, n_train - epoch_position)):
                raw = f.readline()
                if not raw:
                    break
                line = raw.decode("utf-8")
                try:
                    obj = json.loads(line)
                    text = obj.get("text", "") or "".join(
                        m.get("content", "") for m in obj.get("messages", [])
                    )
                    est_tokens = len(text) // 3
                except Exception:
                    est_tokens = len(line) // 3
                chunk_items.append((line, est_tokens))

        if end_pos >= n_train:
            new_epoch_num      = epoch_num + 1
            new_epoch_position = 0
            print(f"\n  [DATA] Epoch {epoch_num} complete — all {n_train} samples seen. Starting epoch {new_epoch_num}.")
        else:
            new_epoch_num      = epoch_num
            new_epoch_position = end_pos

        # On crash resume: skip samples already consumed before the checkpoint
        if local_iters_done > 0:
            samples_already_seen = local_iters_done * profile["grad_accum"] * profile["batch_size"]
            chunk_items = chunk_items[samples_already_seen:]
            print(f"  [RESUME] Skipping {samples_already_seen} already-seen samples (checkpoint at local iter {local_iters_done})")

        # Sort shortest-first: stable memory ramp, avoids early OOM from long outliers
        chunk_items.sort(key=lambda x: x[1])

        # Dynamic max_seq_length: match actual chunk content, cap at profile max
        max_est = chunk_items[-1][1] if chunk_items else 512
        dynamic_max_seq = min(profile["max_seq_length"], max(max_est + 200, 512))

        chunk_lines = [item[0] for item in chunk_items]
        (chunk_data_dir / "train.jsonl").write_text(''.join(chunk_lines))
        print(f"  [DATA] Samples {epoch_position}–{epoch_position + len(chunk_lines)} of epoch {epoch_num} "
              f"({len(chunk_lines)} samples, max_seq_length={dynamic_max_seq})")

        # Epoch 0: skip validation to avoid OOM on first pass.
        # Epoch 1+: 25 val batches for a reliable signal.
        val_batches = 0 if epoch_num == 0 else 25

        # Write LoRA config — rank must be passed via config file, not CLI
        lora_config_path = ADAPTER_DIR / "lora_config.yaml"
        lora_config_path.write_text(
            f"lora_parameters:\n"
            f"  rank: {profile['lora_rank']}\n"
            f"  alpha: {profile['lora_rank']}\n"
            f"  dropout: 0.0\n"
            f"  scale: 1.0\n"
            f"val_batches: {val_batches}\n"
        )

        cmd = [
            "python3", "-m", "mlx_lm", "lora",
            "--model",           base_model,
            "--train",
            "--data",            str(chunk_data_dir),
            "--adapter-path",    str(ADAPTER_DIR),
            "-c",                str(lora_config_path),
            "--iters",           str(iters_to_run),
            "--save-every",      str(profile.get("save_every", iters_to_run)),
            "--batch-size",      str(profile["batch_size"]),
            "--grad-accumulation-steps", str(profile["grad_accum"]),
            "--num-layers",      str(profile["lora_layers"]),
            "--learning-rate",   str(profile["learning_rate"]),
            "--max-seq-length",  str(dynamic_max_seq),
            "--steps-per-eval",  str(iters_to_run),
            "--grad-checkpoint",
        ]
        
        if resume_file.exists():
            cmd.extend(["--resume-adapter-file", str(resume_file)])

        # Force Python GC before handing memory to the subprocess
        gc.collect()

        # Report free memory so OOM pressure is visible before each chunk
        try:
            import psutil
            free_gb = psutil.virtual_memory().available / 1024**3
            print(f"  [MEM] Available before launch: {free_gb:.1f} GB")
        except ImportError:
            pass

        # Subprocess env: disable malloc nano-zone to reduce fragmentation on macOS
        sub_env = os.environ.copy()
        sub_env["MallocNanoZone"] = "0"

        output = run_and_capture(cmd, env=sub_env)

        # Early stopping check
        val_loss = parse_val_loss(output)
        if val_loss is not None:
            val_history.append((total_completed + iters_to_run, val_loss))
            if val_loss < best_val_loss - min_delta:
                best_val_loss = val_loss
                no_improve = 0
                shutil.copy2(adapter_file, ADAPTER_DIR / "adapters_best.safetensors")
                print(f"\n  [EARLY STOP] New best val loss: {val_loss:.4f} — checkpoint saved.")
            else:
                no_improve += 1
                print(f"\n  [EARLY STOP] No improvement {no_improve}/{patience}. "
                      f"Best: {best_val_loss:.4f}, Current: {val_loss:.4f}")

            # Print val loss history
            print("\n  [VAL HISTORY]")
            for i, (step, vl) in enumerate(val_history):
                trend = ""
                if i > 0:
                    diff = vl - val_history[i-1][1]
                    trend = f"  ({'↓' if diff < 0 else '↑'}{abs(diff):.3f})"
                best_marker = " ← best" if vl == best_val_loss else ""
                print(f"    Step {step:>5}: val loss {vl:.4f}{trend}{best_marker}")
        else:
            print("\n  [EARLY STOP] Val loss not found in output — skipping check.")

        # Advance epoch position
        epoch_num      = new_epoch_num
        epoch_position = new_epoch_position

        # After successful run of chunk, update state (include base_model for future resume detection)
        total_completed += iters_to_run
        state_file.write_text(json.dumps({
            "completed": total_completed,
            "base_model": base_model,
            "best_val_loss": best_val_loss,
            "no_improve_chunks": no_improve,
            "epoch_num": epoch_num,
            "epoch_position": epoch_position,
            "val_history": val_history,
        }))

        if val_loss is not None and no_improve >= patience:
            best_adapter = ADAPTER_DIR / "adapters_best.safetensors"
            if best_adapter.exists():
                shutil.copy2(best_adapter, adapter_file)
                print(f"\n  [EARLY STOP] Restored best adapter (val loss: {best_val_loss:.4f})")
            print(f"\n[EARLY STOP] Training stopped after {patience} chunks without improvement.")
            break
        
        if total_completed < total_target_iters:
            print(f"\n[INFO] Chunk complete. Purging inactive memory and cooling down for 15 seconds...")
            subprocess.run(["sudo", "purge"], check=False)
            time.sleep(15)

    print(f"\n✓ Fine-Tuning complete! Reached target of {total_target_iters} iterations.")
    print(f"  Adapters saved to: {ADAPTER_DIR}")

def _default_version_name(profile_name):
    """Generate a versioned model name: psrag-assistant-14b-v2.0.0"""
    import re
    profile = MODEL_PROFILES[profile_name]
    size = re.search(r'(\d+\.?\d*[Bb])', profile["model"])
    size_tag = size.group(1).upper() if size else profile_name
    return f"{FUSED_NAME}-{size_tag}-{MODEL_VERSION}"


def fuse(profile_name, version_name=None, force=False):
    """
    Fuse LoRA adapters into the base model and save as a new versioned directory.

    By default saves to training/models/psrag-assistant-14b-YYYYMMDD so existing
    models are never overwritten. Pass --name to choose a custom name, or --force
    to allow overwriting an existing directory.
    """
    profile = MODEL_PROFILES[profile_name]
    base_model = profile["model"]

    name = version_name or _default_version_name(profile_name)
    fused_path = MODEL_DIR / name

    if fused_path.exists() and not force:
        sys.exit(
            f"\n✗ Output path already exists: {fused_path}\n"
            f"  Use --name <new-name> to pick a different name, or --force to overwrite."
        )

    print(f"\nFusing adapters into base model ({base_model})...")
    print(f"  Output → {fused_path}")

    run([
        "python3", "-m", "mlx_lm", "fuse",
        "--model",        base_model,
        "--adapter-path", str(ADAPTER_DIR),
        "--save-path",    str(fused_path),
        # "--dequantize",  # disabled: 32B dequantized = 65 GB, exceeds 48 GB RAM
    ])

    print(f"\n✓ Model saved to: {fused_path}")
    print(f"  To register in Ollama: python3 finetune.py --register --name {name}")
    return fused_path, name


def register_ollama(version_name=None, ollama_tag=None):
    """
    Register a fused model directory in Ollama.

    --name   : the subdirectory under training/models/ to register
               (defaults to the most recently modified model directory)
    --tag    : the Ollama model tag to use (defaults to --name value)
    """
    if version_name:
        fused_path = MODEL_DIR / version_name
    else:
        # Auto-detect: pick the most recently modified directory in MODEL_DIR
        candidates = [p for p in MODEL_DIR.iterdir() if p.is_dir()]
        if not candidates:
            sys.exit(f"No model directories found in {MODEL_DIR}. Run --fuse first.")
        fused_path = max(candidates, key=lambda p: p.stat().st_mtime)
        version_name = fused_path.name
        print(f"  Auto-detected latest model: {version_name}")

    if not fused_path.exists():
        sys.exit(f"Model not found: {fused_path}. Run --fuse first.")

    tag = ollama_tag or f"{FUSED_NAME}:{MODEL_VERSION}"

    modelfile_path = MODEL_DIR / f"Modelfile.{version_name}"
    # ChatML template — matches the <|im_start|>/<|im_end|> format used in training data
    chatml_template = (
        '{{ if .System }}<|im_start|>system\n'
        '{{ .System }}<|im_end|>\n'
        '{{ end }}'
        '{{ range .Messages }}'
        '{{ if eq .Role "user" }}<|im_start|>user\n{{ .Content }}<|im_end|>\n'
        '{{ else if eq .Role "assistant" }}<|im_start|>assistant\n{{ .Content }}<|im_end|>\n'
        '{{ end }}'
        '{{ end }}'
        '<|im_start|>assistant\n'
    )

    modelfile_path.write_text(
        f'FROM {fused_path}\n\n'
        f'TEMPLATE """{chatml_template}"""\n\n'
        f'SYSTEM """\n'
        f'You are the PSRAG-Assistant, a specialized Odoo 18/19 support assistant.\n\n'
        f'You have live access to the Odoo database via tool tags. To use the database you MUST\n'
        f'emit one of these XML tool tags — nothing else counts as a real database operation:\n\n'
        f'  <ODOO_SEARCH model="..." domain="..." fields="..." limit="..."/>\n'
        f'  <ODOO_READ model="..." id="..." fields="..."/>\n'
        f'  <ODOO_CREATE model="..." values="..."/>\n'
        f'  <ODOO_WRITE model="..." id="..." values="..."/>\n'
        f'  <ODOO_DELETE model="..." ids="..."/>\n'
        f'  <ODOO_CALL model="..." method="..." ids="..."/>\n'
        f'  <ODOO_SQL query="..."/>\n'
        f'  <ODOO_FIELDS model="..."/>\n\n'
        f'STRICT RULES — NEVER BREAK THESE:\n'
        f'1. NEVER invent data. ALL data must come from a tool result.\n'
        f'2. NEVER output code blocks (```json, ```python, ```sql, ```xml).\n'
        f'3. NEVER say "successfully created/found" without a real [Created: model id=N] tool result.\n'
        f'4. To create a record you MUST emit ODOO_CREATE — describing it in text is not creation.\n'
        f'5. NEVER invent IDs. Use only IDs returned by tool results.\n'
        f'6. For multi-step tasks: search first to get real IDs, then create/write.\n'
        f'"""\n\n'
        f'PARAMETER temperature 0.1\n'
        f'PARAMETER num_ctx 65536\n'
        f'PARAMETER stop "<|im_end|>"\n'
        f'PARAMETER stop "<|im_start|>"\n'
    )

    print(f"\nRegistering '{tag}' in Ollama from {fused_path.name}...")
    run(["ollama", "create", tag, "-f", str(modelfile_path)])

    print(f"\n✓ Model '{tag}' is now ready in Ollama!")
    print(f"  Test:        ollama run {tag}")
    print(f"  Use in .env: MODEL_CODE={tag}")


def main():
    parser = argparse.ArgumentParser(description="MLX LoRA Fine-Tuning for PSRAG Assistant")
    parser.add_argument("--profile", choices=["fast", "balanced", "complex", "qwen3-8b", "qwen3.6-27b"],
                        default="balanced", help="Model profile to train/fuse")
    parser.add_argument("--fuse",     action="store_true",
                        help="Fuse adapters into a standalone model (versioned, never overwrites)")
    parser.add_argument("--register", action="store_true",
                        help="Register a fused model in Ollama")
    parser.add_argument("--name",     default=None,
                        help="--fuse: output directory name  |  --register: source directory name")
    parser.add_argument("--tag",      default=None,
                        help="--register only: Ollama model tag (defaults to --name)")
    parser.add_argument("--force",    action="store_true",
                        help="--fuse only: allow overwriting an existing output directory")
    args = parser.parse_args()

    if args.fuse:
        fuse(args.profile, version_name=args.name, force=args.force)
    elif args.register:
        register_ollama(version_name=args.name, ollama_tag=args.tag)
    else:
        finetune(args.profile)

if __name__ == "__main__":
    main()
