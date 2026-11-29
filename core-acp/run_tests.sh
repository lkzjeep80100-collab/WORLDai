#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

export PYTHONPATH="$PWD/core-acp/src:$PWD/core-bridge/src${PYTHONPATH:+:$PYTHONPATH}"

echo "======================================"
echo " CORE ACP ADAPTER TEST SUITE"
echo "======================================"
echo

python core-acp/tests/test_acp_agent.py
python core-acp/tests/test_approval.py

echo
echo "======================================"
echo " CORE ACP ADAPTER: ALL TESTS PASSED"
echo "======================================"
