#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

export PYTHONPATH="$PWD/core-router/src:$PWD/core-tools/src:$PWD/core-permissions/src${PYTHONPATH:+:$PYTHONPATH}"

echo "======================================"
echo " CORE BRAIN ROUTER TEST SUITE"
echo "======================================"
echo

python core-router/tests/test_router.py
echo
python core-router/tests/test_planner.py
echo
python core-router/tests/test_llm_router.py

echo
echo "======================================"
echo " CORE BRAIN ROUTER: ALL TESTS PASSED"
echo "======================================"
