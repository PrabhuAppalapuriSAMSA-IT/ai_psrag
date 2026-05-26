#!/bin/bash
# ============================================================
# Qwen3-8B Odoo Specialist — Full Fine-Tuning Pipeline
# ============================================================
# Runs every step from data generation to Ollama registration.
# Prerequisites: .env configured, Qwen3-8B cached in HF.
#
# Usage:
#   bash ai_psrag/scripts/train_qwen3_8b.sh
#   bash ai_psrag/scripts/train_qwen3_8b.sh --skip-extract   # skip data extraction
#   bash ai_psrag/scripts/train_qwen3_8b.sh --skip-synthetic # skip synthetic generation
# ============================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
AI_DIR="$PROJECT_ROOT/ai_psrag"

SKIP_EXTRACT=false
SKIP_SYNTHETIC=false

for arg in "$@"; do
    case $arg in
        --skip-extract)   SKIP_EXTRACT=true ;;
        --skip-synthetic) SKIP_SYNTHETIC=true ;;
    esac
done

cd "$PROJECT_ROOT"

# Load .env
if [ -f "$AI_DIR/.env" ]; then
    while read -r line || [[ -n "$line" ]]; do
        if [[ ! "$line" =~ ^# ]] && [[ -n "$line" ]] && [[ "$line" =~ = ]]; then
            export "$line"
        fi
    done < "$AI_DIR/.env"
fi

echo ""
echo "============================================================"
echo " Qwen3-8B Odoo Specialist — Fine-Tuning Pipeline"
echo " Project: $PROJECT_ROOT"
echo "============================================================"
echo ""

# ── Step 1: Extract training data from codebase ───────────────
if [ "$SKIP_EXTRACT" = false ]; then
    echo "[1/6] Extracting training data from codebase ..."
    python3 ai_psrag/training/extract_training_data.py
    echo "      ✓ Codebase extraction done"
    echo ""

    echo "      Extracting data from live Odoo (requires .env credentials) ..."
    python3 ai_psrag/training/extract_odoo_data.py || echo "      ⚠ Odoo extraction skipped (check .env credentials)"
    echo ""
else
    echo "[1/6] Skipping extraction (--skip-extract)"
fi

# ── Step 2: Generate synthetic Q&A + tool-use pairs ──────────
if [ "$SKIP_SYNTHETIC" = false ]; then
    echo "[2/6] Generating synthetic training pairs ..."
    echo "      Topics: $(python3 -c "from ai_psrag.training.odoo_topics import TOPICS; print(len(TOPICS))") knowledge + $(python3 -c "from ai_psrag.training.odoo_topics import TOOL_SCENARIOS; print(len(TOOL_SCENARIOS))") tool-use scenarios"
    echo ""

    if [ -n "$ANTHROPIC_API_KEY" ]; then
        echo "      Backend: Claude API (best quality)"
        python3 ai_psrag/training/generate_synthetic.py --all --tag qwen3
    elif command -v gemini &>/dev/null; then
        echo "      Backend: Gemini CLI"
        python3 ai_psrag/training/generate_synthetic.py --all --gemini --tag qwen3
    else
        echo "      Backend: Ollama (qwen2.5-coder:32b)"
        python3 ai_psrag/training/generate_synthetic.py --all --model qwen2.5-coder:32b --tag qwen3
    fi
    echo "      ✓ Synthetic data generated"
    echo ""
else
    echo "[2/6] Skipping synthetic generation (--skip-synthetic)"
fi

# ── Step 3: Merge all data sources ───────────────────────────
echo "[3/6] Merging training data ..."
python3 ai_psrag/training/merge_data.py
echo "      ✓ Merge done"
echo ""

# ── Step 4: Fine-tune Qwen3-8B ───────────────────────────────
echo "[4/6] Fine-tuning Qwen3-8B ..."
echo "      Using watchdog (auto-resume on OOM crash)"
echo ""
bash "$SCRIPT_DIR/train_auto_resume.sh" qwen3-8b
echo ""
echo "      ✓ Fine-tuning complete"
echo ""

# ── Step 5: Fuse adapters ─────────────────────────────────────
echo "[5/6] Fusing adapters into standalone model ..."
python3 ai_psrag/training/finetune.py --profile qwen3-8b --fuse
echo "      ✓ Fuse complete"
echo ""

# ── Step 6: Register with Ollama ─────────────────────────────
echo "[6/6] Registering model in Ollama ..."
python3 ai_psrag/training/finetune.py --profile qwen3-8b --register
echo ""
echo "============================================================"
echo " Pipeline complete!"
echo ""
echo " Update .env:"
echo "   MODEL_CODE=psrag-assistant:v2.0.0"
echo ""
echo " Test:"
echo "   ollama run psrag-assistant:v2.0.0"
echo "============================================================"