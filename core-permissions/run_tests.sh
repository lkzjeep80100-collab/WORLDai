#!/data/data/com.termux/files/usr/bin/bash
set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT/.."

echo "======================================"
echo " CORE PERMISSIONS TEST SUITE"
echo "======================================"
echo

python core-permissions/tests/test_permissions.py

echo
python core-permissions/tests/test_authorization_trust.py

echo
python core-permissions/tests/test_identity_memory_authorization.py

echo
python core-permissions/tests/test_security.py

echo
python core-permissions/tests/test_founder_mode.py

echo
echo "======================================"
echo " CORE PERMISSIONS: ALL TESTS PASSED"
echo "======================================"
