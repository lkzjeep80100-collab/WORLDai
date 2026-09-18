#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
STATE="$ROOT/core-android/state"
KEYSTORE="$STATE/core-android-debug.jks"
PASSWORD_FILE="$STATE/core-android-debug.password"
ALIAS="core-debug"

mkdir -p "$STATE"
chmod 700 "$STATE" || true

if [[ ! -f "$KEYSTORE" || ! -f "$PASSWORD_FILE" ]]; then
  PASSWORD="$(python - <<'PY'
import secrets
print(secrets.token_urlsafe(32))
PY
)"
  printf '%s
' "$PASSWORD" > "$PASSWORD_FILE"
  chmod 600 "$PASSWORD_FILE"
  keytool -genkeypair     -keystore "$KEYSTORE"     -storepass "$PASSWORD"     -keypass "$PASSWORD"     -alias "$ALIAS"     -keyalg RSA     -keysize 3072     -validity 10000     -dname "CN=CORE Android Debug,O=WORLDai,C=FR"     >/dev/null 2>&1
  chmod 600 "$KEYSTORE"
  echo "Created stable local CORE Android debug signing key."
else
  PASSWORD="$(cat "$PASSWORD_FILE")"
  echo "Reusing existing stable CORE Android debug signing key."
fi

test -s "$KEYSTORE"
test -n "$PASSWORD"

base64 "$KEYSTORE" | tr -d '
' |   gh secret set CORE_ANDROID_KEYSTORE_B64
printf '%s' "$PASSWORD" |   gh secret set CORE_ANDROID_KEYSTORE_PASSWORD

echo "GitHub signing secrets updated."
echo "Local signing material stays under ignored core-android/state/."
