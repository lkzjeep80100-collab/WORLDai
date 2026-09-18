# CORE Android UI Bridge v0.1

**System:** WORLDai  
**Entity:** CORE  
**Status:** implementation complete, live-device checkpoint pending  
**Date:** 2026-09-18

This document is operational. It does not modify CORE's canonical identity.

## Objective

Give CORE a narrow, auditable Android perception/action layer without
granting an arbitrary shell.

The prototype uses the Android Debug Bridge already installed in Termux.
ADB is a transport for the prototype, not part of CORE's identity.

## Implemented perception

- detect the authorized ADB device;
- read the current foreground package;
- capture the screen as PNG;
- dump the Android UI hierarchy with `uiautomator`;
- parse visible/clickable nodes and their bounds;
- locate nodes by text, content description or resource id;
- persist observations only under `core-android/state/`.

## Implemented actions

The low-level adapter contains only explicit operations:

- tap at coordinates;
- tap one uniquely selected UI node;
- swipe;
- conservative ASCII text input;
- Back / Home key events;
- open Android Settings;
- launch one explicit package.

There is no arbitrary `adb shell <user supplied command>` tool.

## CORE tool integration

Registered tools:

- `android.screen.observe`
- `android.ui.inspect`
- `android.app.open`
- `android.ui.action`

`android.ui.action` is Level 2 (`MODERATE_EXTERNAL`). It therefore does not
execute until an exact signed authorization covers:

- actor;
- action `android.ui.action`;
- service `android-ui`;
- destination Android package;
- scope `interactive`.

The generic UI action also checks the foreground package immediately before
the action and verifies that the action did not escape to another package.

## Short-lived UI permit

A founder can issue a temporary signed package-scoped permit:

```bash
python core-android/authorize_ui.py com.example.app --minutes 15
```

For the external ChatGPT bridge actor:

```bash
python core-android/authorize_ui.py com.example.app \
  --actor external:chatgpt --minutes 15
```

The signing secret is never printed. The permit expires automatically and
does not authorize shell execution, identity changes, payments, or other
CORE capabilities.

## Live checkpoint

With the phone unlocked and an authorized ADB device connected:

```bash
python core-android/checkpoint.py
```

The checkpoint performs a deliberately harmless sequence:

1. capture current screen + UI hierarchy;
2. open Android Settings;
3. verify `com.android.settings` is foreground;
4. perform one package-guarded swipe;
5. capture again and verify the screen changed;
6. return to Home;
7. persist the observations under ignored runtime state.

A PASS demonstrates the first real loop:

`PERCEIVE → VERIFY PACKAGE → ACT → PERCEIVE AGAIN → VERIFY`

## Security boundaries

- no arbitrary shell tool;
- action risk is owned by the registered ToolDefinition;
- Level 2 actions require signed authorization;
- authorizations do not expand to another package;
- stale UI plans fail if foreground package changes;
- canonical CORE files are outside Android UI runtime state;
- screenshots/UI dumps are ignored by Git;
- Bridge Level 3-4 tools remain blocked.

## Known limitations

- ADB must currently be launched/connected from Termux by the human.
- The Remote Desktop Commander app cannot execute Termux's private ADB
  binary because of Android application sandboxing.
- Screenshot understanding is not yet connected to a local/cloud vision
  model; v0.1 primarily uses Android's structured UI hierarchy.
- Unicode text input is intentionally restricted in v0.1.
- Generic taps can still have meaningful consequences inside an authorized
  package, so permits are short-lived and package-scoped.
- Native Android service/Keystore integration remains a later migration.

## Direct ChatGPT-to-Termux file transport

Android application sandboxing prevents Remote Desktop Commander from
executing Termux's private `adb` binary directly. v0.1 therefore includes a
narrow file transport:

`Remote Desktop → request JSON → Termux worker → CORE ToolExecutor → ADB`

The worker accepts only these tool names:

- `android.foreground.package`
- `android.screen.observe`
- `android.ui.inspect`
- `android.app.open`
- `android.ui.action`

It does not accept arbitrary commands or arbitrary CORE tools. Each request
is idempotent by request id, responses are written atomically, and Level 2
screen/action operations still require signed package-scoped authorization.

Start the full checkpoint and worker with:

```bash
bash core-android/start_checkpoint.sh
```

After this process is running, an authorized external agent can place
allowlisted request files in `core-android/state/inbox/` and read verified
responses from `core-android/state/responses/`.
