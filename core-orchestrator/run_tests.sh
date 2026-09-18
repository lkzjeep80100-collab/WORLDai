#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

export PYTHONPATH="$PWD/core-orchestrator/src:$PWD/core-router/src:$PWD/core-tools/src:$PWD/core-permissions/src:$PWD/core-runtime/src:$PWD/core-memory/src:$PWD/core-memory/adapters${PYTHONPATH:+:$PYTHONPATH}"

echo "======================================"
echo " CORE END-TO-END LOOP TEST SUITE"
echo "======================================"
echo

python core-orchestrator/tests/test_core_loop.py

echo
echo "======================================"
echo " CORE END-TO-END LOOP: ALL TESTS PASSED"
echo "======================================"
