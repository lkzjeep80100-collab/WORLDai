# CORE Android Native Bridge v0.1

**System:** WORLDai
**Entity:** CORE
**Status:** PASS — v0.1.1 built, installed and live background-persistence verified on the real phone
**Date:** 2026-09-18

This is operational infrastructure. It does not modify CORE's canonical
identity, personality, mission, history or preservation files.

## Why this bridge exists

ADB proved that CORE can perceive Android on the real phone, but ADB wireless
is an unsuitable permanent dependency: it depends on debugging state,
pairing and a Wi-Fi transport.

The native bridge moves Android perception/action into an
`AccessibilityService` that lives on the phone. Termux remains a replaceable
worker. The service talks only over loopback:

`CORE Runtime → Permission Engine → native client → 127.0.0.1:8765 → Android AccessibilityService`

No Wi-Fi is required for this transport.

## Native capabilities

The service source currently implements:

- current foreground package;
- accessibility hierarchy retrieval;
- Android screenshot capture;
- tap;
- swipe;
- focused-field text replacement;
- Back and Home;
- launch one explicit package.

Android exposes window content when `canRetrieveWindowContent` is declared,
gesture dispatch when `canPerformGestures` is declared, and screenshot
capture when `canTakeScreenshot` is declared.
## Trust boundary

The Android process does **not** expose an arbitrary shell.

The loopback server accepts only an explicit operation allowlist. UI actions
carry an `expected_package` guard so a stale plan cannot silently act after
focus changes.

The server binds to `127.0.0.1` only. All non-pairing operations require a
random 256-bit bridge token. The token is generated in the Android app and
is never printed by CORE.

Initial local pairing uses a six-digit, five-minute code shown by the native
app. `core-android/pair_native.py` exchanges that code over loopback and
stores the resulting token at:

`core-android/state/native-token`

That state directory is ignored by Git and the token file is written mode
`0600`.

The existing CORE Permission Engine remains above this transport. A valid
native bridge token means only "this local process may speak to the narrow
Android bridge"; it does not replace CORE's signed Level 2 package-scoped
authorization.

## Backend selection

`core-orchestrator/src/bootstrap.py` now selects the native backend when:

1. `core-android/state/native-token` exists; and
2. the native bridge authenticates successfully.

Otherwise it falls back to the existing ADB prototype.

The same registered CORE tools are therefore preserved:

- `android.foreground.package`
- `android.screen.observe`
- `android.ui.inspect`
- `android.app.open`
- `android.ui.action`
## Build

The native project is under:

`core-android/native/`

It uses Android Gradle Plugin 9.4.0, Gradle 9.6 and Java 17. The GitHub CI
workflow builds a debug APK and uploads it as the artifact:

`core-android-native-debug`

The local phone does not currently have an Android SDK installed in Termux,
so GitHub Actions is the intended first build path.

## First installation checkpoint

After the APK is built and installed:

1. Open **CORE Android Bridge**.
2. Open Android Accessibility settings from the app.
3. Enable **CORE Android Bridge**.
4. Return to the app and note the six-digit pairing code.
5. In Termux run `python core-android/pair_native.py` and enter that code.
6. Run `bash core-android/start_native.sh`.

The native checkpoint deliberately opens Android Settings, captures its
structured UI and screenshot, performs one package-guarded harmless swipe,
captures again, verifies that the screen changed, and returns Home.

Only a real successful device run may change this document's status to
`PASS`.

## Persistence hardening update

The next debug build adds a sticky foreground keep-alive service, a visible
low-priority runtime notification, a bridge watchdog, package-replacement /
boot restart hooks, and a battery-background settings shortcut. CI can use a
stable private debug signing key from repository secrets so future debug APKs
can update in place after the one-time signing-key migration.

## Current limitations

- APK build/install/pairing/live checkpoint are validated on the real phone.
- The keep-alive update still requires a new APK build/install/live validation.
- Accessibility must still be enabled manually by the user once.
- Some secure windows can refuse screenshot capture by Android design.
- A user or OS can disable the AccessibilityService at any time.
- The native token is file-backed on the Termux side; Android Keystore-backed
  authorization remains a later hardening step.
- The complete CORE runtime is still in Termux; only the Android UI boundary
  is native in v0.1.

## v0.1.1 persistence hardening

The Android app now adds a user-visible foreground keep-alive service using
the Android `specialUse` foreground-service type. The manifest declares
`FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_SPECIAL_USE`, and a service-level
`PROPERTY_SPECIAL_USE_FGS_SUBTYPE` explanation.

The keep-alive service is `START_STICKY`, survives task removal, posts an
ongoing notification, and runs a five-second watchdog. The watchdog asks the
AccessibilityService to restart the loopback BridgeServer if its thread has
stopped.

The app also registers `BOOT_COMPLETED` and `MY_PACKAGE_REPLACED` handling
so it can request the keep-alive service again after reboot or an app update.
The main activity now exposes both AccessibilityService and persistent-service
status and links to Android battery/background settings.

This hardening does not bypass Accessibility consent, package guards, bridge
authentication, or CORE's Permission Engine.

## Stable debug signing and release

`core-android/setup_signing.sh` creates a stable local debug signing key under
the Git-ignored Android state directory and uploads only the encoded key and
password to GitHub Actions secrets. The key itself is never committed.

`core-android/release_v011.sh` runs the full local verification suite, stages
only the Runtime v0.2 / Android v0.1.1 release files, pushes them, waits for CI,
downloads the signed APK artifact, and opens the Android package installer.

The already-installed v0.1 APK was produced before stable signing was set up,
so the first v0.1.1 install may require one uninstall/reinstall if Android
reports a signing-certificate mismatch. Builds after that use the stable key.
