"""
Odoo 19.0 Training Data Extractor Codebase JSONL (PSRAG Version)
==================================================================
Reads Python, XML, and other Odoo source files from PSRAG and core sources
to generate Q&A training pairs in MLX-LoRA format.

Output:
    ai_psrag/training/data/train.jsonl
    ai_psrag/training/data/valid.jsonl
"""

import json
import random
import re
import sys
from pathlib import Path

BASE   = Path("/Users/admin/PycharmProjects/19.0")
OUTPUT = BASE / "ai_psrag/training/data"
OUTPUT.mkdir(parents=True, exist_ok=True)

# PSRAG Specific Sources
CUSTOM_SOURCES = [
    BASE / "psrag",
]

# Odoo Core: All modules
# Community addons (all)
_community = BASE / "c19.0" / "addons"
CORE_COMMUNITY = [
    d for d in sorted(_community.iterdir())
    if d.is_dir() and (d / "__manifest__.py").exists()
] if _community.exists() else []

# Enterprise addons (all)
_enterprise = BASE / "e19.0"
CORE_ENTERPRISE = [
    d for d in sorted(_enterprise.iterdir())
    if d.is_dir() and (d / "__manifest__.py").exists()
] if _enterprise.exists() else []

# Combine all sources
SOURCES = CUSTOM_SOURCES + CORE_COMMUNITY + CORE_ENTERPRISE

# ──────────────────────────────────────────────────────────
# Helper Functions
# ──────────────────────────────────────────────────────────

def read_file(path):
    """Safely reads a file and returns its content."""
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()
    except Exception:
        return ""


def collect_files(ext):
    """Collects files with a specific extension from all sources."""
    files = []
    for src in SOURCES:
        if not src.exists():
            continue
        for f in src.rglob(f"*{ext}"):
            if "__pycache__" in str(f) or ".git" in str(f):
                continue
            files.append(f)
    return files


# Generator 1 — Python Model Classes

def extract_python_pairs():
    """Generates Q&A pairs from Python classes (Odoo Models)."""
    pairs = []
    for f in collect_files(".py"):
        content = read_file(f)
        if not content or "class " not in content:
            continue

        # Extract module name from path
        module = f.parts[-3] if len(f.parts) >= 3 else f.stem

        # Extract classes
        classes = re.findall(
            r'(class\s+\w+\([^)]*\):.*?)(?=\nclass\s|\Z)',
            content, re.DOTALL
        )
        for cls in classes:
            cls = cls.strip()
            if len(cls) < 100:
                continue

            # Class name
            name_match = re.search(r'class\s+(\w+)', cls)
            if not name_match:
                continue
            cls_name = name_match.group(1)

            # _name (Odoo Model Name)
            model_match = re.search(r"_name\s*=\s*['\"]([^'\"]+)['\"]", cls)
            model_name  = model_match.group(1) if model_match else cls_name

            pairs.append({
                "prompt": (
                    f"Explain the Odoo model `{model_name}` "
                    f"from the module `{module}`."
                ),
                "completion": (
                    f"The model `{model_name}` in module `{module}` "
                    f"is defined as follows:\n\n```python\n{cls[:1200]}\n```"
                ),
            })

            # Extract methods
            methods = re.findall(r'    def\s+(\w+)\(self[^)]*\):[^\n]*\n((?:        [^\n]*\n)*)', cls)
            for mname, mbody in methods:
                if mname.startswith("_compute") or mname.startswith("_onchange") or not mname.startswith("_"):
                    pairs.append({
                        "prompt": (
                            f"How does the method `{mname}` "
                            f"in model `{model_name}` work?"
                        ),
                        "completion": (
                            f"Method `{mname}` in `{model_name}` ({module}):\n\n"
                            f"```python\n    def {mname}(self):\n{mbody.rstrip()}\n```"
                        ),
                    })
    return pairs


# Generator 2 — XML Views

def extract_xml_pairs():
    """Generates Q&A pairs from XML records (Views/Actions)."""
    pairs = []
    for f in collect_files(".xml"):
        content = read_file(f)
        if not content:
            continue

        module = f.parts[-3] if len(f.parts) >= 3 else f.stem

        # Extract View Records
        views = re.findall(
            r'<record[^>]+model=["\']ir\.ui\.view["\'][^>]*>(.*?)</record>',
            content, re.DOTALL
        )
        for view in views:
            name_match = re.search(r'<field name="name">([^<]+)</field>', view)
            model_match = re.search(r'<field name="model">([^<]+)</field>', view)
            if not name_match:
                continue
            view_name  = name_match.group(1).strip()
            view_model = model_match.group(1).strip() if model_match else "unknown"

            pairs.append({
                "prompt": (
                    f"Show the XML view `{view_name}` "
                    f"for model `{view_model}` from module `{module}`."
                ),
                "completion": (
                    f"View `{view_name}` for `{view_model}` in module `{module}`:\n\n"
                    f"```xml\n<record ...>\n{view[:1200]}\n</record>\n```"
                ),
            })
    return pairs


# Generator 3 — Manifest / Module Overview

def extract_manifest_pairs():
    """Generates Q&A pairs from module manifests."""
    pairs = []
    for f in collect_files("__manifest__.py"):
        content = read_file(f)
        if not content:
            continue
        module = f.parent.name
        pairs.append({
            "prompt":  f"What does the Odoo module `{module}` do?",
            "completion": (
                f"The module `{module}` has the following manifest:\n\n"
                f"```python\n{content[:1000]}\n```"
            ),
        })
    return pairs

# Merge + Save

MAX_CHARS = 6000  # ~1500 Tokens — safe for most context windows


def to_mlx_format(pair):
    """Formats a pair into the chat-like structure required by MLX-LM."""
    prompt     = pair["prompt"]
    completion = pair["completion"]

    total = len(prompt) + len(completion)
    if total > MAX_CHARS:
        max_comp = MAX_CHARS - len(prompt) - 100
        if max_comp < 200:
            return None
        completion = completion[:max_comp] + "\n... (truncated)"

    return {
        "text": (
            f"<|im_start|>user\n{prompt}<|im_end|>\n"
            f"<|im_start|>assistant\n{completion}<|im_end|>"
        )
    }


def save_jsonl(pairs, path):
    """Saves pairs to a JSONL file."""
    written = 0
    with open(path, "w", encoding="utf-8") as f:
        for p in pairs:
            formatted = to_mlx_format(p)
            if formatted is None:
                continue
            f.write(json.dumps(formatted, ensure_ascii=False) + "\n")
            written += 1
    print(f"  Saved: {path} ({written} entries)")


def main():
    print("\n PSRAG Training Data Extractor")
    print("="*60)
    print(f" Sources: {len(SOURCES)} directories")
    
    all_pairs = []
    
    print(" Extracting Python Models...")
    py_pairs = extract_python_pairs()
    all_pairs += py_pairs
    print(f"Found {len(py_pairs)} pairs.")

    print(" Extracting XML Views...")
    xml_pairs = extract_xml_pairs()
    all_pairs += xml_pairs
    print(f"Found {len(xml_pairs)} pairs.")

    print(" Extracting Manifests...")
    mf_pairs = extract_manifest_pairs()
    all_pairs += mf_pairs
    print(f"Found {len(mf_pairs)} pairs.")

    if not all_pairs:
        print("\nError: No data extracted!")
        return

    # Shuffle and split (90% Train / 10% Validation)
    random.shuffle(all_pairs)
    split     = int(len(all_pairs) * 0.9)
    train     = all_pairs[:split]
    valid     = all_pairs[split:]

    save_jsonl(train, OUTPUT / "train.jsonl")
    save_jsonl(valid, OUTPUT / "valid.jsonl")

    print(f"\nFinished! {len(all_pairs)} total pairs extracted.")


if __name__ == "__main__":
    main()
