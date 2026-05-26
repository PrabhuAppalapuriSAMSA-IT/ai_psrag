#!/bin/bash
# ============================================================
# PSRAG Assistant Setup — Odoo 18/19 / Apple M4 Pro 48 GB
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
AI_DIR="$PROJECT_ROOT/ai_psrag"
ENV_FILE="$AI_DIR/.env"

echo ""
echo "======================================================"
echo " PSRAG Assistant Setup"
echo " Hardware: Apple M4 Pro / 48 GB"
echo "======================================================"
echo ""

# ── 1. Create .env if missing ─────────────────────────────
echo "[1/6] Checking configuration ..."

if [ ! -f "$ENV_FILE" ]; then
    echo "      Creating default .env ..."
cat > "$ENV_FILE" <<EOF
# Odoo credentials (for live DB access and data extraction)
ODOO_URL=https://your-instance.odoo.com
ODOO_DB=your_database
ODOO_USER=your_email@example.com
ODOO_PASSWORD=your_api_key_or_password

# Paths (auto-detected from project root — change only if your layout differs)
ODOO_BASE=$PROJECT_ROOT
ODOO_BASE_18=
CHROMA_DB_PATH=$PROJECT_ROOT/ai_psrag/data/chroma_db

# Faster Hugging Face downloads
HF_HUB_ENABLE_HF_TRANSFER=1

# Models (update MODEL_CODE after fine-tuning and registering)
MODEL_CODE=psrag-assistant
MODEL_EMBED=nomic-embed-text

# Ollama
OLLAMA_BASE_URL=http://localhost:11434

# Anthropic Claude API (only needed for synthetic data generation)
ANTHROPIC_API_KEY=

# Hugging Face token (only needed for gated models like Llama, Mistral, Gemma)
# Get yours at: https://huggingface.co/settings/tokens
HF_TOKEN=
EOF
    echo "      .env created: $ENV_FILE"
    echo "      Edit it now to add your Odoo credentials before continuing."
fi

# Load .env variables into the current shell
echo "      Loading .env ..."
while read -r line || [[ -n "$line" ]]; do
    if [[ ! "$line" =~ ^# ]] && [[ -n "$line" ]] && [[ "$line" =~ = ]]; then
        export "$line"
    fi
done < "$ENV_FILE"

# ── 2. Check Ollama ───────────────────────────────────────
echo ""
echo "[2/6] Checking Ollama ..."
if ! command -v ollama &>/dev/null; then
    echo "      Ollama not found. Install from https://ollama.com then re-run this script."
    exit 1
else
    echo "      Ollama found: $(ollama --version)"
fi

# ── 3. Pull embedding model ───────────────────────────────
echo ""
echo "[3/6] Pulling embedding model ..."

if [ -n "$MODEL_EMBED" ]; then
    echo "      → ollama pull $MODEL_EMBED"
    ollama pull "$MODEL_EMBED"
    echo "      Embedding model ready."
fi

# Note: MODEL_CODE (your fine-tuned model) is created after training.
# Run: python3 ai_psrag/training/finetune.py --fuse then --register

# ── 4. Python dependencies ────────────────────────────────
echo ""
echo "[4/6] Installing Python dependencies ..."
pip3 install -q -r "$AI_DIR/requirements.txt"
pip3 install -q mlx-lm langchain-text-splitters
pip3 install -q hf-transfer
echo "      Dependencies installed."

# Persist HF_HUB_ENABLE_HF_TRANSFER in .env if not already set
if ! grep -q "HF_HUB_ENABLE_HF_TRANSFER" "$ENV_FILE"; then
    echo "" >> "$ENV_FILE"
    echo "# Faster Hugging Face downloads" >> "$ENV_FILE"
    echo "HF_HUB_ENABLE_HF_TRANSFER=1" >> "$ENV_FILE"
    echo "      Added HF_HUB_ENABLE_HF_TRANSFER=1 to .env"
fi

# ── 5. Create directories ─────────────────────────────────
echo ""
echo "[5/6] Creating data directories ..."
mkdir -p "$AI_DIR/data/chroma_db"
mkdir -p "$AI_DIR/training/data"
mkdir -p "$AI_DIR/training/models"
mkdir -p "$AI_DIR/training/adapters"
mkdir -p "$AI_DIR/training/docs"

# ── 6. Pre-download base model ────────────────────────────
echo ""
echo "[6/6] Pre-downloading base model for fine-tuning ..."
echo ""
echo "      Profiles:"
echo "        fast     — Qwen2.5-Coder-7B-Instruct-4bit   (~4.5 GB)"
echo "        balanced — Qwen2.5-14B-Instruct-4bit         (~9 GB)  [default]"
echo "        complex  — Qwen2.5-32B-Instruct-4bit         (~18 GB)"
echo ""
read -r -p "      Profile to download [fast/balanced/complex] (Enter to skip): " PROFILE

case "$PROFILE" in
    fast)    HF_MODEL="mlx-community/Qwen2.5-Coder-7B-Instruct-4bit" ;;
    balanced) HF_MODEL="mlx-community/Qwen2.5-14B-Instruct-4bit" ;;
    complex)  HF_MODEL="mlx-community/Qwen2.5-32B-Instruct-4bit" ;;
    *)
        echo "      Skipping model download."
        HF_MODEL=""
        ;;
esac

if [ -n "$HF_MODEL" ]; then
    echo ""
    echo "      → snapshot_download('$HF_MODEL')"
    echo "        (resumes automatically if interrupted)"
    echo ""
    python3 -c "
import os, sys
from huggingface_hub import snapshot_download

model  = '$HF_MODEL'
token  = os.getenv('HF_TOKEN') or None

# Try fast parallel download first; fall back to standard on failure
for attempt, use_transfer in enumerate([(True, 'hf_transfer (fast)'), (False, 'standard (reliable)')], 1):
    fast, label = use_transfer
    os.environ['HF_HUB_ENABLE_HF_TRANSFER'] = '1' if fast else '0'
    # Remove any .incomplete shards left by a stuck hf_transfer session
    import glob, pathlib
    cache = pathlib.Path.home() / '.cache/huggingface/hub'
    for f in cache.glob('**/*.incomplete'):
        f.unlink(missing_ok=True)
    print(f'[Attempt {attempt}] Using {label}...')
    try:
        snapshot_download(model, token=token)
        print('Download complete.')
        sys.exit(0)
    except Exception as e:
        print(f'[Attempt {attempt}] Failed: {e}')
        if attempt == 2:
            print('Both download methods failed. Check your connection and retry.')
            sys.exit(1)
"
    echo ""
    echo "      Model cached and ready for finetune.py --profile $PROFILE"
fi

echo ""
echo "======================================================"
echo " Setup complete!"
echo "======================================================"
echo ""
echo " Next steps (follow README.md Step 2 onwards):"
echo ""
echo "   Step 2 — Edit .env:          ai_psrag/.env"
echo "   Step 3 — Edit access rules:  ai_psrag/access_rules.yaml"
echo "   Step 4 — Index codebase:     python3 ai_psrag/context/ingest.py"
echo "   Step 5 — Extract & train:    python3 ai_psrag/training/extract_training_data.py"
echo "                                python3 ai_psrag/training/finetune.py --profile balanced"
echo "   Step 6 — Start API server:   uvicorn ai_psrag.api_server:app --port 8000"
echo ""
echo "======================================================"