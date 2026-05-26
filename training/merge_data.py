"""
Merge Training Data (PSRAG Version)
==================================
Combines all JSONL sources into a final dataset:
    - odoo_data.jsonl         (Odoo XML-RPC Extraction)
    - claude_sessions.jsonl   (Claude Chat Export)
    - train.jsonl             (Codebase Extraction)

Outputs:
    ai_psrag/training/data/train_final.jsonl
    ai_psrag/training/data/valid_final.jsonl

Usage:
    python3 ai_psrag/training/merge_data.py
"""

import json
import random
import hashlib
from pathlib import Path

DATA = Path("/Users/admin/PycharmProjects/19.0/ai_psrag/training/data")

SOURCES = [
    ("odoo_data.jsonl",          "Odoo API Extraction"),
    ("claude_sessions.jsonl",    "Claude Sessions"),
    ("train.jsonl",              "Codebase Extraction"),
    ("synthetic.jsonl",          "Synthetic Data"),
    ("odoo_docs.jsonl",          "Official Odoo 19 Docs"),
    ("tool_use.jsonl",           "Tool-use Examples"),
    ("jsonrpc_tool_pairs.jsonl", "JSON-RPC Tool Pairs"),
    ("chat_sessions.jsonl",      "Real Chat Sessions"),
]

# Auto-discover any tagged variants: synthetic_*.jsonl, tool_use_*.jsonl, batch_*.jsonl
def _discover_tagged(data_dir: Path) -> list:
    extra = []
    for pattern, label_prefix in [
        ("synthetic_*.jsonl", "Synthetic"),
        ("tool_use_*.jsonl",  "Tool-use"),
        ("batch_k*.jsonl",    "Knowledge batch"),
        ("batch_t*.jsonl",    "Tool-use batch"),
    ]:
        for f in sorted(data_dir.glob(pattern)):
            extra.append((f.name, f"{label_prefix} [{f.stem}]"))
    return extra

def load_jsonl(path):
    """Safely loads a JSONL file."""
    if not path.exists():
        return []
    lines = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    lines.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return lines


def main():
    print("\nMerging Training Data...\n")

    all_sources = SOURCES + _discover_tagged(DATA)
    all_pairs = []
    for filename, label in all_sources:
        pairs = load_jsonl(DATA / filename)
        if pairs:
            print(f"  {label:<35} {len(pairs):>4} pairs")
            all_pairs.extend(pairs)

    if not all_pairs:
        print("No data found to merge. Please run extraction scripts first.")
        return

    # Deduplication using MD5 hash for exact matching
    # Slicing [:150] can cause accidental data loss if prompts start the same way.
    seen = set()
    unique = []
    for p in all_pairs:
        text_content = p.get("text", "")
        # Create a unique hash of the full content
        content_hash = hashlib.md5(text_content.encode('utf-8')).hexdigest()
        
        if content_hash not in seen:
            seen.add(content_hash)
            unique.append(p)

    removed = len(all_pairs) - len(unique)
    print(f"\n  Total pairs:                   {len(all_pairs)}")
    print(f"  Duplicates removed:            {removed}")
    print(f"  Unique pairs available:        {len(unique)}")

    # Shuffle and split (90% Train / 10% Validation)
    random.shuffle(unique)
    split = int(len(unique) * 0.9)
    train = unique[:split]
    valid = unique[split:]

    def save(pairs, name):
        path = DATA / name
        with open(path, "w", encoding="utf-8") as f:
            for p in pairs:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
        print(f"  Saved: {path} ({len(pairs)} pairs)")

    print()
    save(train, "train_final.jsonl")
    save(valid, "valid_final.jsonl")

    print("\n✓ Finished. Start fine-tuning with:")
    print("  python3 ai_psrag/training/finetune.py --profile balanced")


if __name__ == "__main__":
    main()
