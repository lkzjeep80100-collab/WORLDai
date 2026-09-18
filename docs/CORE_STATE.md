# CORE — Current Implementation State

**System:** WORLDai
**Entity:** CORE
**Snapshot date:** 2026-09-18
**Base checkpoint reported before this update:** `b39290e` — `add CORE permission engine and security controls`

This file is operational documentation. It is **not** a canonical identity document and must not override files in `core-identity/canonical/` or `docs/canonical-spec/`.

## Implemented organs

| Organ | State | Implementation |
|---|---|---|
| Identity | PASS | Canonical preservation files + presence/integrity reader |
| Memory | PASS | Structured records, SQLite persistence, supersedes history, identity write guard |
| Runtime | PASS | Lifecycle `SLEEP → LISTEN → THINK → PLAN → ASK → ACT → VERIFY → REMEMBER`, synchronous Event Bus |
| Permissions | PASS | Risk levels 0–4, `ASK ONCE THEN EXECUTE`, signed persistent grants, revocation/expiry, non-expanding scope, external-data isolation, JSONL audit |
| Tools | PASS (v0.1) | Registry, definition-owned risk, permission gate, executor, verification, audit and runtime events |
| Brain Router | PASS (v0.2) | Deterministic single-step routing plus a narrow multi-step planner; unsupported intents do not invent actions |
| Orchestration Loop | PASS (v0.2) | Single-step cycle plus multi-step goal → plan → several tools → verify each → synthesize → persistent result memory → listen |
| CORE Bridge | PASS (v0.1) | Authenticated loopback HTTP transport; Level 0-2 RPC reaches the Permission Engine, while Level 3-4 stays bridge-blocked |
| Android UI Bridge | PARTIAL / NATIVE BUILD PENDING (v0.1) | Real-phone ADB perception validated; native AccessibilityService source + authenticated loopback transport implemented; APK build/install/live native checkpoint pending |

## CORE Tools v0.1

The Tool Registry is the source of truth for each tool's risk level and for how tool arguments map to material permission fields. Callers cannot choose a lower risk or silently redefine authorization scope at execution time.

Initial deterministic tools:

- `project.status` — Level 0 / observation. Reads WORLDai project structure only.
- `file.read` — Level 0 / observation. Reads UTF-8 project files, blocks path escape and credential-like/sensitive paths, and caps output size.
- `directory.create` — Level 1 / reversible. Creates one non-protected project directory when the parent exists.
- `file.write` — Level 1 / reversible. Creates UTF-8 files or atomically replaces existing files only with an exact SHA-256 precondition; canonical/security state paths are blocked and replacements are locally backed up.

Execution path:

`PLAN/ASK → Tool Registry → ActionRequest → Permission Engine → ACT → Executor → VERIFY → Audit → Runtime Event → REMEMBER → LISTEN`

Moderate/sensitive tools are not included in the default registry yet. There is no arbitrary shell executor, destructive tool, payment tool, publication tool or unrestricted network tool.

## Runtime tool events

The Event Bus now includes:

- `TOOL_REQUESTED`
- `TOOL_ALLOWED`
- `TOOL_PERMISSION_REQUIRED`
- `TOOL_COMPLETED`
- `TOOL_FAILED`

These events are runtime signals, not authorization by themselves.

## Security invariants

- Canonical CORE files are not modified by this implementation update.
- Tool risk belongs to the registered `ToolDefinition`, not to caller arguments.
- Material authorization fields (service, destination, account, amount, etc.) are derived by the registered tool definition before permission evaluation.
- A tool that requires authorization does not execute before permission is granted.
- External data does not automatically become an authorized instruction.
- `file.read` cannot escape the project root and blocks common credential/key paths.
- `file.write` cannot escape the project root, cannot modify canonical identity/spec or trust/runtime state paths, requires optimistic SHA-256 matching before replacement, and writes atomically with a local backup.
- Important tool outcomes are written to the audit log with action, reason, permission basis, result, verification, timestamp and affected systems.
- Identity-memory writes require a signed, scoped, active authorization proof; forged, out-of-scope, expired and revoked proofs are rejected.

## Authorization trust prototype

Higher-risk authorization grants are no longer accepted as raw in-process `Authorization` objects. The prototype now requires a signed authorization issued by the local founder authority, verifies the signature before persistence/use, preserves grants across restart, supports expiry and revocation, and rejects modified signed grant payloads.

The current signing key is file-backed and local to the Termux prototype. This protects against accidental/raw self-authorization and detects grant tampering, but it is **not** a hardware security boundary and is not rollback-proof against a fully compromised device. The native Android runtime should migrate signing/verification to Android Keystore or another hardware-backed trust mechanism.

## Brain Router and end-to-end loop

Brain Router v0.2 keeps the deterministic single-step route and adds a narrow multi-step planner for WORLDai gap analysis. The original cycle remains:

`MESSAGE → MEMORY CONTEXT → THINK → ROUTE → PLAN → PERMISSION → TOOL → VERIFY → REMEMBER → LISTEN`

The new workflow path is:

`GOAL → MEMORY CONTEXT → MULTI-STEP PLAN → TOOL 1 → VERIFY → REMEMBER → TOOL 2 → VERIFY → REMEMBER → TOOL 3 → VERIFY → SYNTHESIZE → FINAL MEMORY → LISTEN`

The first workflow inspects `project.status`, reads `docs/CORE_STATE.md`, reads the canonical architecture specification, then produces a grounded summary of missing organs and documented limitations. Every tool call still crosses the same registry, permission, verification, audit and memory boundaries.

## Known limitations

- The identity verifier checks presence/readability and reports hashes, but the trusted external hash root is not yet enforced by code.
- Event delivery is synchronous and in-process; no durable event queue/replay exists yet.
- Tool audit JSONL is append-only by convention but is not cryptographically tamper-evident.
- Brain Router remains deterministic. It supports project-status routing and one narrow multi-step WORLDai gap-analysis workflow; no LLM-backed planning/routing provider is connected yet.
- Permission-required orchestration can pause in `ASK`, but conversational grant/resume is not implemented yet.
- CORE Bridge v0.1 is loopback-only; Level 2 calls require signed scope authorization, and no native remote transport from ChatGPT to the phone is connected yet.
- Android UI Bridge ADB perception was validated on the real phone; the ADB gesture checkpoint hit an Android input-injection permission boundary before the native migration. A native AccessibilityService transport is now implemented in source but has not yet been built, installed or live-validated.

## Automated verification

GitHub Actions workflow: `.github/workflows/core-ci.yml`

It runs Identity, Memory, Runtime, Permissions and Tools test suites on pushes to `main` and on pull requests.

Local verification from the repository root:

```bash
python core-identity/verify.py
bash core-memory/run_tests.sh
bash core-runtime/run_tests.sh
bash core-permissions/run_tests.sh
bash core-tools/run_tests.sh
bash core-router/run_tests.sh
bash core-orchestrator/run_tests.sh
bash core-bridge/run_tests.sh
bash core-android/run_tests.sh
```

Run the first complete live local cycle:

```bash
python core-orchestrator/cli.py "Donne-moi l’état du projet WORLDai"
```

Run the first validated multi-step workflow:

```bash
python core-orchestrator/workflow_cli.py "Analyse WORLDai et dis-moi ce qu'il manque"
```

## Next engineering step

The local cycle now exists. The next hardening path is:

1. add a safe grant/resume path for cycles paused in `ASK`;
2. make multi-step planning adaptive to intermediate tool results while preserving the same permission boundary;
3. connect an LLM-backed planner/router behind the registry, verification and permission layers;
4. pair CORE Bridge with a secure remote/native transport without exposing its token;
5. build/install the native Android AccessibilityService, pair it locally with Termux, pass the native perception/action checkpoint, then migrate the signing root toward Android Keystore.
