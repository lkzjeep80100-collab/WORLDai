# CORE Android Persistence v0.1.1

**System:** WORLDai
**Entity:** CORE
**Status:** source implemented; build/install/live persistence test pending
**Date:** 2026-09-18

This update hardens the already validated native Android bridge against the
process being reclaimed while CORE is in the background.

## Added

- native foreground keep-alive service with visible ongoing notification;
- `specialUse` foreground-service declaration;
- watchdog that asks the AccessibilityService to restore the loopback bridge;
- bridge thread health reporting and restart path;
- `START_STICKY` service restart semantics;
- boot/package-replaced receiver for runtime recovery;
- notification permission request on Android 13+;
- direct battery/background settings shortcut in the CORE Android UI;
- source-level persistence regression test.
## Runtime boundary

The AccessibilityService remains the only component allowed to inspect or act
through Android accessibility APIs. The keep-alive service does not receive a
new shell, planner or unrestricted execution surface.

The loopback bridge remains bound to 127.0.0.1 and token-authenticated.
Existing package guards and CORE Permission Engine checks remain unchanged.

The keep-alive watchdog only restores the local bridge when the already
user-enabled AccessibilityService is connected. It cannot programmatically
enable Accessibility for the user.

## Android lifecycle

Opening CORE Android Bridge starts the foreground keep-alive service. When the
AccessibilityService connects it also requests the keep-alive service and
ensures the bridge server is running.

If the bridge thread dies while the process survives, the watchdog recreates
it. If Android recreates the sticky foreground service, the service checks the
AccessibilityService again.
A boot/package-replaced receiver requests foreground runtime recovery. This
remains subject to Android/OEM lifecycle rules; Xiaomi battery policy can
still require the user to allow unrestricted background activity.

## Signing

The Android project now supports a stable debug signing key supplied through
GitHub secrets. Local signing material stays under ignored
`core-android/state/`; it is not committed to Git.

The first installation made with the stable key may require uninstalling the
older CI-debug-signed APK once. After that, later APKs signed with the same
stable key can update in place.

## Verification still required

Do not mark this persistence patch PASS until:
1. source/unit tests pass;
2. GitHub Android build passes;
3. the new APK is installed;
4. Accessibility is enabled;
5. the native bridge reports persistent=true;
6. the app is backgrounded long enough to reproduce the old failure window;
7. CORE can still execute and verify a harmless Settings action.
