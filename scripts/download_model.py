"""
Reliable model downloader — downloads each file individually with retry.
No hf_transfer: uses standard HTTP with timeout so it never hangs forever.

Usage:
    python3 ai_psrag/scripts/download_model.py [fast|balanced|complex]
"""

import os
import sys
import time
from huggingface_hub import hf_hub_download, list_repo_files

PROFILES = {
    # Qwen2.5 family
    "fast":     "mlx-community/Qwen2.5-Coder-7B-Instruct-4bit",
    "balanced": "mlx-community/Qwen2.5-14B-Instruct-4bit",
    "complex":  "mlx-community/Qwen2.5-32B-Instruct-4bit",
    # Qwen3 family (faster inference, better reasoning)
    "qwen3-8b":   "mlx-community/Qwen3-8B-4bit",
    "qwen3.6-27b": "mlx-community/Qwen3.6-27B-4bit",
}

TIMEOUT    = 120   # seconds per file attempt before retry
MAX_RETRY  = 5

os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "0"   # standard downloader only
os.environ["HF_HUB_DOWNLOAD_TIMEOUT"]   = str(TIMEOUT)

def download(repo_id: str, token: str = None):
    print(f"\nFetching file list for {repo_id} ...")
    files = list(list_repo_files(repo_id, token=token))
    print(f"  {len(files)} files to download\n")

    for i, filename in enumerate(files, 1):
        for attempt in range(1, MAX_RETRY + 1):
            try:
                print(f"  [{i:2}/{len(files)}] {filename} (attempt {attempt})")
                hf_hub_download(
                    repo_id=repo_id,
                    filename=filename,
                    token=token,
                )
                print(f"         ✓")
                break
            except Exception as e:
                print(f"         ✗ {e}")
                if attempt < MAX_RETRY:
                    wait = attempt * 5
                    print(f"         retrying in {wait}s ...")
                    time.sleep(wait)
                else:
                    print(f"         FAILED after {MAX_RETRY} attempts — aborting.")
                    sys.exit(1)

    print(f"\n✓ {repo_id} fully downloaded.")


if __name__ == "__main__":
    profile = sys.argv[1] if len(sys.argv) > 1 else "balanced"
    if profile not in PROFILES:
        print(f"Unknown profile '{profile}'. Choose: {', '.join(PROFILES)}")
        sys.exit(1)

    token = os.getenv("HF_TOKEN") or None
    download(PROFILES[profile], token=token)