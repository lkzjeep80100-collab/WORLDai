# CORE Android Runtime v0.2

**System:** WORLDai
**Entity:** CORE
**Status:** PASS — automated suites green and live persistent mission execution validated
**Date:** 2026-09-18

This is operational infrastructure. It does not modify CORE's canonical identity.

## Runtime path

MISSION -> DURABLE TASK -> ROUTER/PLANNER -> PERMISSION -> TOOL -> VERIFY -> MEMORY -> TASK RESULT

v0.1 proved real native Android perception/action. v0.2 adds durable missions and
restart-safe task state above the existing Permission Engine and Tool Registry.

## Persistent task states

- QUEUED
- RUNNING
- WAITING_PERMISSION
- COMPLETED
- FAILED
- UNSUPPORTED

Task state lives under core-runtime/state/ and is ignored by Git. Writes are
atomic and locally file-locked. A RUNNING task found after an interrupted
runtime is returned to QUEUED rather than being reported as completed.

WAITING_PERMISSION is durable. Resume does not bypass authorization: the task
is planned again and the Permission Engine evaluates the new action again.

## Adaptive planning

The deterministic planner keeps the WORLDai project-gap workflow and adds
adaptive Android observation plus bounded screen interaction. CORE first
observes the actual foreground package. Only from that verified result may it
derive a package-scoped observation or UI-inspection step.

For commands such as `Appuie sur "À propos du téléphone"`, CORE inspects the
current hierarchy, requires exactly one visible node whose text or accessibility
description matches the requested label, derives that node's center coordinates,
then executes one `android.ui.action` tap. Ambiguous or missing targets produce
no action.

A deterministic smoke workflow opens Android Settings, verifies the foreground
package, locates `À propos du téléphone`, and taps it. Live validation completed
successfully on-device through the native AccessibilityService bridge.

Observation, inspection and UI action remain Level 2 and therefore require
matching signed package-scoped authorization. If focus changes, the package
guard blocks the stale action.

Unknown goals remain UNSUPPORTED. v0.2 does not invent tools or actions.

## Founder standing L2 mode

The founder has enabled a standing Android operational mode for Level 0–2
work. It does not weaken PermissionEngine matching.

When a supported Android Level 2 task pauses for permission, Runtime v0.2 may
create one signed authorization for the exact action, actor, package, service
and scope, then requeue the task. The next execution must still pass the same
PermissionEngine and package guard.

This automatic exact-grant path is limited to the current Android observation,
inspection and UI-action tools. Packages whose identifiers look financial,
authentication, password, wallet or crypto related stay manual. Level 3 and
Level 4 remain outside this mode.

The live mode switch is kept under the Git-ignored permission state directory
and can be disabled without changing CORE's canonical permission doctrine.

## Mission ingress

core-android/src/mission_transport.py accepts only:
- mission id
- natural-language goal

A mission cannot choose its tool, risk, actor, permission scope, shell command
or authorization. The ingress actor is fixed to external:chatgpt.

## Daemon

core-android/runtime_daemon.py:
1. acquires a single-instance lock;
2. recovers interrupted tasks;
3. accepts narrow mission files;
4. executes queued tasks through CORE;
5. persists outcomes;
6. writes a heartbeat to core-android/state/runtime-v02.json.

core-android/runtime_ctl.sh provides start, stop, status and restart.

The daemon exposes no arbitrary shell transport.

## Current boundary

The AccessibilityService is native and system-managed while enabled. The task
supervisor still runs in Termux in v0.2. If Android kills Termux, durable task
state survives and interrupted work is recovered when the daemon starts again.

The native Android bridge now has reboot/update recovery source in v0.1.1,
but the Python task supervisor still lives in Termux and does not yet restart
automatically after a full phone reboot. A later native runtime stage can move
task supervision into the Android app and migrate authorization trust toward
Android Keystore without changing CORE's identity.
