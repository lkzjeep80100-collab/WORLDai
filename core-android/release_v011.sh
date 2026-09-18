#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

STATE="$ROOT/core-android/state"
mkdir -p "$STATE"
LOG="$STATE/release-v011.log"
: > "$LOG"
exec > >(tee -a "$LOG") 2>&1

echo "[1/7] Stable Android signing"
bash core-android/setup_signing.sh

echo "[2/7] Local CORE verification"
python core-identity/verify.py
bash core-memory/run_tests.sh
bash core-runtime/run_tests.sh
bash core-permissions/run_tests.sh
bash core-tools/run_tests.sh
bash core-router/run_tests.sh
bash core-orchestrator/run_tests.sh
bash core-bridge/run_tests.sh
bash core-android/run_tests.sh

# A previous interrupted release may have left only this release staged.
# Reset the index without touching working-tree changes, then restage the
# explicit allowlist below.
git reset --quiet

echo "[3/7] Stage only CORE Runtime v0.2 + Android v0.1.1 files"
git add   .gitignore   .github/workflows/core-ci.yml   core-router/src/router.py   core-router/tests/test_router.py   core-router/src/planner.py   core-router/tests/test_planner.py   core-orchestrator/src/multi_step.py   core-orchestrator/src/task_runtime.py   core-orchestrator/task_cli.py   core-orchestrator/tests/test_task_runtime.py   core-orchestrator/run_tests.sh   core-android/src/mission_transport.py   core-android/runtime_daemon.py   core-android/runtime_ctl.sh   core-android/setup_signing.sh   core-android/release_v011.sh   core-android/tests/test_mission_transport.py   core-android/tests/test_native_persistence_source.py   core-android/run_tests.sh
git add   core-android/native/app/build.gradle   core-android/native/app/src/main/AndroidManifest.xml   core-android/native/app/src/main/java/ai/world/core/MainActivity.java   core-android/native/app/src/main/java/ai/world/core/CoreKeepAliveService.java   core-android/native/app/src/main/java/ai/world/core/CoreBootReceiver.java   core-android/native/app/src/main/java/ai/world/core/CoreAccessibilityService.java   core-android/native/app/src/main/java/ai/world/core/BridgeServer.java   docs/CORE_ANDROID_NATIVE_BRIDGE_v0.1.md   docs/CORE_ANDROID_RUNTIME_v0.2.md   docs/CORE_STATE.md

git diff --cached --check

if git diff --cached --quiet; then
  echo "No release changes to commit."
else
  git commit -m "harden CORE Android persistence and runtime v0.2"
fi

echo "[4/7] Push"
git push origin main
SHA="$(git rev-parse HEAD)"
echo "Commit: $SHA"
echo "[5/7] Wait for GitHub Actions"
RUN_ID=""
for _ in $(seq 1 30); do
  RUN_ID="$(gh run list     --commit "$SHA"     --limit 1     --json databaseId     --jq '.[0].databaseId // empty' 2>/dev/null || true)"
  [[ -n "$RUN_ID" ]] && break
  sleep 2
done

if [[ -z "$RUN_ID" ]]; then
  echo "Could not locate the GitHub Actions run for $SHA" >&2
  exit 3
fi

echo "Run: $RUN_ID"
gh run watch "$RUN_ID" --exit-status

echo "[6/7] Download signed APK"
APK_DIR="$ROOT/core-android/state/apk-v011"
rm -rf "$APK_DIR"
mkdir -p "$APK_DIR"
gh run download "$RUN_ID"   -n core-android-native-debug   -D "$APK_DIR"

APK="$(find "$APK_DIR" -type f -name '*.apk' | head -n 1)"
test -n "$APK"
DEST="$HOME/storage/shared/Download/CORE-Android-0.1.1-debug.apk"
cp "$APK" "$DEST"
echo "APK ready: $DEST"

echo "[7/7] Open Android installer"
echo "If Android reports a signature conflict, uninstall the old CORE Android"
echo "Bridge once, then reopen this APK. Future builds use the stable key."
termux-open   --content-type application/vnd.android.package-archive   "$DEST"

echo
echo "Release pipeline complete. Finish the Android install/update UI."
