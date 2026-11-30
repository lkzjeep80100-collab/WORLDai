#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

echo "======================================"
echo " WORLDai TOOL TEST SUITE"
echo "======================================"
echo

python tools/tests/test_setup_hermes_nvim.py

echo
echo " WORLDai TOOL TESTS: ALL PASSED"
echo "======================================"
