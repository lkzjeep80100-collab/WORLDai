#!/data/data/com.termux/files/usr/bin/bash
set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

echo "======================================"
echo " CORE IDENTITY TEST SUITE"
echo "======================================"
echo

python core-identity/tests/test_verify.py

echo
echo "======================================"
echo " CORE IDENTITY: ALL TESTS PASSED"
echo "======================================"
