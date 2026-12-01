#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

export PYTHONPATH="$PWD/core-android/src:$PWD/core-tools/src:$PWD/core-permissions/src:$PWD/core-runtime/src${PYTHONPATH:+:$PYTHONPATH}"

echo "======================================"
echo " CORE ANDROID UI BRIDGE TEST SUITE"
echo "======================================"
echo

python core-android/tests/test_ui_model.py
echo
python core-android/tests/test_adb_client.py
echo
python core-android/tests/test_android_tools.py

python core-android/tests/test_founder_allowlist_gate.py
echo
python core-android/tests/test_file_transport.py
echo
python core-android/tests/test_native_client.py
echo
python core-android/tests/test_native_browser_source.py
echo
python core-android/tests/test_native_persistence_source.py
echo
python core-android/tests/test_mission_transport.py
echo
python core-android/tests/test_interaction_layer.py

echo
echo "======================================"
echo " CORE ANDROID UI BRIDGE: ALL TESTS PASSED"
echo "======================================"
