#!/bin/bash
# ============================================================
# PSRAG Assistant — Auto-Resume Training Watchdog
# ============================================================
# This script runs the fine-tuning process and automatically
# restarts it if it crashes (e.g., due to an Out of Memory error).
# It will keep resuming from the latest checkpoint until the
# training exits cleanly (Code 0).

PROFILE=${1:-balanced}
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FINETUNE_SCRIPT="$SCRIPT_DIR/../training/finetune.py"

echo "======================================================"
echo " Starting Auto-Resume Watchdog for profile: $PROFILE"
echo "======================================================"

MAX_RESTARTS=2
RESTART_COUNT=0

while [ $RESTART_COUNT -lt $MAX_RESTARTS ]; do
    echo ""
    echo "[Watchdog] Starting training attempt $((RESTART_COUNT + 1)) of $MAX_RESTARTS..."
    
    # Run the python script
    python3 "$FINETUNE_SCRIPT" --profile "$PROFILE"
    EXIT_CODE=$?
    
    if [ $EXIT_CODE -eq 0 ]; then
        echo ""
        echo "[Watchdog] ✓ Training completed successfully!"
        break
    else
        echo ""
        echo "⚠️ [Watchdog] Training crashed with exit code $EXIT_CODE."
        RESTART_COUNT=$((RESTART_COUNT + 1))
        
        if [ $RESTART_COUNT -lt $MAX_RESTARTS ]; then
            echo "[Watchdog] Waiting 10 seconds for GPU memory to clear before resuming..."
            sleep 10
        else
            echo "[Watchdog] ❌ Maximum restarts ($MAX_RESTARTS) reached. Aborting."
            exit 1
        fi
    fi
done
