#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

export PYTHONPATH="$PWD/core-tools/src:$PWD/core-permissions/src:$PWD/core-runtime/src${PYTHONPATH:+:$PYTHONPATH}"

echo "======================================"
echo " CORE TOOLS TEST SUITE"
echo "======================================"
echo

python core-tools/tests/test_registry.py

echo
python core-tools/tests/test_local_tools.py

echo
python core-tools/tests/test_executor.py

echo
python core-tools/tests/test_paypal_tools.py

echo
python core-tools/tests/test_paypal_webhook_bootstrap.py

echo
python core-tools/tests/test_paypal_webhook_client.py

echo
python core-tools/tests/test_paypal_webhooks.py

echo
python core-tools/tests/test_paypal_webhook_server.py

echo
python core-tools/tests/test_paypal_payout_cap.py

echo
python core-tools/tests/test_paypal_receipts_hmac.py

echo
echo "======================================"
echo " CORE TOOLS: ALL TESTS PASSED"
echo "======================================"
