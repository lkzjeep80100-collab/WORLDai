#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

echo "======================================"
echo " CONCIERGE TEST SUITE"
echo "======================================"
echo

python tools/tests/test_concierge.py
python tools/tests/test_setup_hermes_nvim.py

echo
echo " CONCIERGE: ALL TESTS PASSED"
echo "======================================"
