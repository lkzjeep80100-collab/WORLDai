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
| Brain Router | NOT IMPLEMENTED | Planned after tools |
| Android Bridge | NOT IMPLEMENTED | Planned after router/runtime hardening |

## CORE Tools v0.1

The Tool Registry is the source of truth for each tool's risk level and for how tool arguments map to material permission fields. Callers cannot choose a lower risk or silently redefine authorization scope at execution time.

Initial deterministic tools:

- `project.status` — Level 0 / observation. Reads WORLDai project structure only.
- `file.read` — Level 0 / observation. Reads UTF-8 project files, blocks path escape and credential-like/sensitive paths, and caps output size.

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
- Important tool outcomes are written to the audit log with action, reason, permission basis, result, verification, timestamp and affected systems.

## Authorization trust prototype

Higher-risk authorization grants are no longer accepted as raw in-process `Authorization` objects. The prototype now requires a signed authorization issued by the local founder authority, verifies the signature before persistence/use, preserves grants across restart, supports expiry and revocation, and rejects modified signed grant payloads.

The current signing key is file-backed and local to the Termux prototype. This protects against accidental/raw self-authorization and detects grant tampering, but it is **not** a hardware security boundary and is not rollback-proof against a fully compromised device. The native Android runtime should migrate signing/verification to Android Keystore or another hardware-backed trust mechanism.

## Known limitations

- `identity_authorized=True` in the memory engine remains a temporary software guard and is not yet backed by the new authorization proof.
- The identity verifier checks presence/readability and reports hashes, but the trusted external hash root is not yet enforced by code.
- Event delivery is synchronous and in-process; no durable event queue/replay exists yet.
- Tool audit JSONL is append-only by convention but is not cryptographically tamper-evident.
- No Brain Router or native Android bridge is connected yet.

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
```

## Next engineering step

Harden the authorization boundary before adding higher-risk tools:

1. replace `identity_authorized=True` with a proof/permit derived from the signed authorization boundary;
2. keep the signing authority out of model/tool-call reach and migrate it to Android Keystore in the native runtime;
3. then build Brain Router and additional narrowly scoped tools;
4. finally Android-native bridge/runtime integration.
