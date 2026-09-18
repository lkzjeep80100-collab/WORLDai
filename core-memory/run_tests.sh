#!/data/data/com.termux/files/usr/bin/bash
set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

echo "======================================"
echo " CORE MEMORY TEST SUITE"
echo "======================================"
echo

python core-memory/test_memory_engine.py

echo
python core-memory/tests/test_identity_guard.py

echo
python core-memory/tests/persistence_write.py

echo
echo "--- Simulating CORE process restart ---"
echo

python core-memory/tests/persistence_read.py

echo
echo "======================================"
echo " CORE MEMORY: ALL TESTS PASSED"
echo "======================================"
