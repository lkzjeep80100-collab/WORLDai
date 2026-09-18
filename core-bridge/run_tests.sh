#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$PWD/core-android/src:$PWD/core-bridge/src:$PWD/core-orchestrator/src:$PWD/core-router/src:$PWD/core-tools/src:$PWD/core-permissions/src:$PWD/core-runtime/src:$PWD/core-memory/src:$PWD/core-memory/adapters${PYTHONPATH:+:$PYTHONPATH}"

echo "======================================"
echo " CORE BRIDGE TEST SUITE"
echo "======================================"
echo

python core-bridge/tests/test_auth.py
python core-bridge/tests/test_service.py
python core-bridge/tests/test_http.py

echo
echo "======================================"
echo " CORE BRIDGE: ALL TESTS PASSED"
echo "======================================"
