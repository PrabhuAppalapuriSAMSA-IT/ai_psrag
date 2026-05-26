"""
Official Odoo Developer Documentation Extractor
================================================
Clones the official Odoo documentation repository for both 18.0 and 19.0,
extracts developer tutorials and API references, converts them into Q&A
training pairs, and saves the RST source files for ChromaDB ingestion.

Outputs:
    ai_psrag/training/data/odoo_docs.jsonl    (Q&A training pairs)
    ai_psrag/training/docs/18.0/              (RST files for ChromaDB ingest)
    ai_psrag/training/docs/19.0/              (RST files for ChromaDB ingest)

Usage:
    python3 ai_psrag/training/extract_odoo_docs.py
    python3 ai_psrag/training/extract_odoo_docs.py --version 18.0
    python3 ai_psrag/training/extract_odoo_docs.py --version 19.0
    python3 ai_psrag/training/extract_odoo_docs.py --version both  (default)
"""

import json
import subprocess
import shutil
import re
import argparse
from pathlib import Path

BASE       = Path("/Users/admin/PycharmProjects/19.0")
OUTPUT_DIR = BASE / "ai_psrag/training/data"
DOCS_DIR   = BASE / "ai_psrag/training/docs"   # persisted RST for ChromaDB
TMP_DIR    = BASE / "ai_psrag/training/tmp_docs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)

REPO_URL  = "https://github.com/odoo/documentation.git"
MAX_CHARS = 6000


def run(cmd) -> bool:
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        print(f"  Error: {result.stderr[:200]}")
    return result.returncode == 0


def to_training_record(version: str, title: str, content: str) -> dict | None:
    prompt     = f"What does the official Odoo {version} documentation say about {title}?"
    completion = f"According to the official Odoo {version} developer documentation for '{title}':\n\n{content}"
    total = len(prompt) + len(completion)
    if total > MAX_CHARS:
        max_comp = MAX_CHARS - len(prompt) - 100
        if max_comp < 200:
            return None
        completion = completion[:max_comp] + "\n... (truncated)"
    return {
        "text": (
            f"<|im_start|>user\n{prompt.strip()}<|im_end|>\n"
            f"<|im_start|>assistant\n{completion.strip()}<|im_end|>"
        )
    }


def clean_rst(text: str) -> str:
    text = re.sub(r'\.\. toctree::.*?(?=\n\S)', '', text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r':ref:`([^`<]+)(?:<[^>]+>)?`', r'\1', text)
    text = re.sub(r'\.\. (note|warning|tip|important)::\n', r'\n**\1:**\n', text, flags=re.IGNORECASE)
    return text.strip()


def extract_title(file_path: Path, content: str) -> str:
    lines = content.split('\n')
    for i, line in enumerate(lines[:5]):
        if set(line.strip()) in [{'='}, {'-'}, {'~'}, {'^'}] and i > 0:
            return lines[i - 1].strip()
    return file_path.stem.replace('_', ' ').title()


def process_version(version: str) -> list:
    """Clone docs for one version, copy RST to docs/<version>/, return training pairs."""
    clone_dir   = TMP_DIR / version
    persist_dir = DOCS_DIR / version
    pairs       = []

    print(f"\n  [{version}] Cloning odoo/documentation branch {version}...")
    if clone_dir.exists():
        shutil.rmtree(clone_dir)

    success = run([
        "git", "clone", "--depth", "1", "-b", version,
        REPO_URL, str(clone_dir),
    ])
    if not success:
        print(f"  [{version}] Clone failed — skipping.")
        return pairs

    dev_dir = clone_dir / "content" / "developer"
    if not dev_dir.exists():
        print(f"  [{version}] Developer docs not found at {dev_dir} — skipping.")
        shutil.rmtree(clone_dir)
        return pairs

    rst_files = list(dev_dir.rglob("*.rst"))
    print(f"  [{version}] Found {len(rst_files)} RST files.")

    # Persist RST files for ChromaDB ingestion (INGEST_PATHS includes docs/18.0 and docs/19.0)
    if persist_dir.exists():
        shutil.rmtree(persist_dir)
    shutil.copytree(dev_dir, persist_dir)
    print(f"  [{version}] Developer docs saved to: training/docs/{version}/")

    # Generate Q&A training pairs
    for file_path in rst_files:
        try:
            raw = file_path.read_text(encoding="utf-8")
        except Exception:
            continue
        content = clean_rst(raw)
        if len(content) < 100:
            continue
        title  = extract_title(file_path, content)
        record = to_training_record(version, title, content)
        if record:
            pairs.append(record)

    print(f"  [{version}] Generated {len(pairs)} training pairs.")
    shutil.rmtree(clone_dir)
    return pairs


def main():
    parser = argparse.ArgumentParser(description="Extract Odoo developer docs for training")
    parser.add_argument(
        "--version", choices=["18.0", "19.0", "both"], default="both",
        help="Which Odoo version(s) to extract (default: both)"
    )
    args = parser.parse_args()

    print("\n=== Odoo Official Developer Docs Extractor ===")

    versions = ["18.0", "19.0"] if args.version == "both" else [args.version]
    all_pairs = []

    for v in versions:
        all_pairs.extend(process_version(v))

    if TMP_DIR.exists():
        shutil.rmtree(TMP_DIR)

    if not all_pairs:
        print("\nNo training pairs generated.")
        return

    output_file = OUTPUT_DIR / "odoo_docs.jsonl"
    with open(output_file, "w", encoding="utf-8") as f:
        for p in all_pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    print(f"\n✓ {len(all_pairs)} total training pairs → {output_file}")
    print(f"✓ RST source files kept in training/docs/ for ChromaDB ingestion")
    print("\nNext steps:")
    print("  python3 ai_psrag/training/merge_data.py")
    print("  python3 ai_psrag/context/ingest.py --reset   (re-index with new docs)")


if __name__ == "__main__":
    main()