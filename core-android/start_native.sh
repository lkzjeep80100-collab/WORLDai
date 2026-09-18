#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

mkdir -p core-android/state
LOG="$ROOT/core-android/state/start-native.log"
exec > >(tee -a "$LOG") 2>&1
echo
echo "=== $(date -Iseconds) ==="

echo "[1/4] CORE Android unit/integration tests"
bash core-android/run_tests.sh

echo
echo "[2/4] Native AccessibilityService perception/action checkpoint"
python core-android/native_checkpoint.py

echo
echo "[3/4] Granting external:chatgpt a 15-minute Settings-only UI permit"
python core-android/authorize_ui.py com.android.settings --actor external:chatgpt --minutes 15

echo
echo "[4/4] Starting CORE Android worker on native transport"
echo "Leave this Termux session open. Ctrl+C stops the worker."
exec python core-android/worker.py
