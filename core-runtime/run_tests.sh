#!/data/data/com.termux/files/usr/bin/bash
set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

echo "======================================"
echo " CORE RUNTIME TEST SUITE"
echo "======================================"
echo

python core-runtime/tests/test_lifecycle.py

echo
python core-runtime/tests/test_event_bus.py

echo
python core-runtime/tests/test_runtime.py

echo
python core-runtime/tests/test_event_journal_integrity.py

echo
python core-runtime/tests/test_checkpoint.py

echo
echo "======================================"
echo " CORE RUNTIME: ALL TESTS PASSED"
echo "======================================"
