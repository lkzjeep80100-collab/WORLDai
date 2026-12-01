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
| Runtime | PASS | Lifecycle `SLEEP → LISTEN → THINK → PLAN → ASK → ACT → VERIFY → REMEMBER`, synchronous Event Bus plus durable JSONL event journal/replay; journal records form a SHA-256 hash chain verified on read, with size-based rotation, sealed-segment retention and compaction; signed external head checkpoints (`core-runtime/cli_checkpoint.py`) anchor the journal so tail truncation and history rewrite become detectable |
| Permissions | PASS | Risk levels 0–4, `ASK ONCE THEN EXECUTE`, signed persistent grants, revocation/expiry, non-expanding scope, external-data isolation, JSONL audit |
| Tools | PASS (v0.1) | Registry, definition-owned risk, permission gate, executor, verification, audit and runtime events |
| Brain Router | PASS (v0.2) | Deterministic single-step routing plus adaptive Android observation and bounded visible-node screen interaction; unsupported intents do not invent actions |
| Orchestration Loop | PASS (v0.2) | Single-step cycle plus multi-step goal → plan → several tools → verify each → synthesize → persistent result memory → listen |
| CORE Bridge | PASS (v0.1) | Authenticated loopback HTTP transport; Level 0-2 RPC reaches the Permission Engine, while Level 3-4 stays bridge-blocked |
| CORE ACP Adapter | PASS (v0.2) | ACP agent over NDJSON stdio (`core-acp/`), BridgeService client with no privileges; honest PERMISSION_REQUIRED/DENIED reporting; opt-in interactive `session/request_permission` round trip mapping a client choice to a short-expiry signed founder grant (risk 2-3, no irreversible, same trust model as `founder-chat-approval`); hermes.nvim-compatible client surface plus sample Neovim glue (`core-acp/clients/hermes.lua`) |
| Android UI Bridge | PASS (v0.1.1) | Native AccessibilityService live-validated; sticky specialUse foreground keep-alive, five-second bridge watchdog, reboot/update receiver and stable signing are built, installed and background-live-verified |
| Persistent Task Runtime | PASS (v0.2) | Durable mission/task journal, interrupted-task recovery, WAITING_PERMISSION persistence, adaptive Android observation plus verified visible-node tap workflows, and active Termux daemon heartbeat validated |

## CORE Tools v0.1

The Tool Registry is the source of truth for each tool's risk level and for how tool arguments map to material permission fields. Callers cannot choose a lower risk or silently redefine authorization scope at execution time.

Initial deterministic tools:

- `project.status` — Level 0 / observation. Reads WORLDai project structure only.
- `file.read` — Level 0 / observation. Reads UTF-8 project files, blocks path escape and credential-like/sensitive paths, and caps output size.
- `directory.create` — Level 1 / reversible. Creates one non-protected project directory when the parent exists.
- `file.write` — Level 1 / reversible. Creates UTF-8 files or atomically replaces existing files only with an exact SHA-256 precondition; canonical/security state paths are blocked and replacements are locally backed up.

Execution path:

`PLAN/ASK → Tool Registry → ActionRequest → Permission Engine → ACT → Executor → VERIFY → Audit → Runtime Event → REMEMBER → LISTEN`

Moderate/sensitive tools are registered behind explicit signed authorization.
There is still no arbitrary shell executor, destructive tool, publication tool
or unrestricted network tool. PayPal tools (`finance.paypal.*`) exist and stay
founder-gated: the PayPal account comes from `CORE_PAYPAL_ACCOUNT` (no
hard-coded address; webhook payee verification fails closed when unset), real
payouts are refused unless `CORE_PAYPAL_MAX_PAYOUT` is configured, approvals
are single-use (`max_uses=1`), and persisted receipts are HMAC-verified when
`CORE_PAYPAL_RECEIPT_HMAC_KEY` is set — unsigned or tampered receipts are
refused on read. Android app opening (`android.app.open`,
`interaction.open` package kind) is gated by the founder allowlist
(`founder-android-allowlist.json`): packages outside the allowlist are
refused at execution, on every path (direct, bridge, model-routed).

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
- Event delivery remains synchronous and in-process, but published events are now durably journaled to JSONL with explicit replay support. The journal hash chain detects modification or removal of any retained record, and a signed head checkpoint (`cli_checkpoint.py snapshot` / `verify`) detects tail truncation and history rewrite — but only while the founder keeps anchoring the head hash somewhere the attacker cannot rewrite. Records written before the chain existed are accepted only at the head of the journal (legacy records after chained records fail closed). A determined attacker who controls both the machine and every external anchor location remains stronger; Android Keystore stays the planned evolution.
- Tool audit JSONL is append-only by convention but is not cryptographically tamper-evident.
- Brain Router remains deterministic. It now supports WORLDai gap analysis, adaptive Android observation, and exact visible-node tap workflows, but no LLM-backed planning/routing provider is connected yet. The previously dormant `OllamaBrain` (core-router/src/llm_router.py, documented in docs/CORE_BRAIN_OLLAMA_v0.3.md) is now wired into `CoreLoop.handle_message` as an opt-in bounded fallback: deterministic routing runs first, and only when it returns UNSUPPORTED does the model get consulted (env `CORE_LLM_BRAIN=1`, `CORE_OLLAMA_URL`, `CORE_OLLAMA_MODEL`). Each consultation is audited as an `LLM_ROUTE_CONSULTED` runtime event, model proposals stay bound to the registered tool list, and every proposed plan still crosses the permission engine unchanged. The multi-step planner follows the same pattern: an opt-in `OllamaWorkflowPlanner` (env `CORE_LLM_PLANNER=1`) decomposes previously unsupported goals into a short sequence of registered tool calls (bounded step count, registry-validated steps), audited by the same `LLM_ROUTE_CONSULTED` event with `kind: workflow`, and every proposed step still crosses the permission engine unchanged.
- Persistent tasks can stop in `WAITING_PERMISSION`; a narrow `APPROVE_ONCE` transport now signs exact scoped grants and resumes them, but a polished first-class Android permission UI is not implemented yet.
- CORE Bridge v0.1 is loopback-only; Level 2 calls still require exact signed scope authorization.
- Native Android perception/action is live-validated. The persistent task supervisor still runs in Termux and is not yet an Android boot-persistent native service.
- Android Keystore-backed signing and a hardware-rooted authorization chain remain future hardening work.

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

Native Android control is live-validated and Runtime v0.2 source now adds durable missions, interrupted-task recovery, explicit WAITING_PERMISSION resume and an adaptive package-scoped Android observation plan. After v0.2 verification, the next hardening path is:

1. move founder authorization signing toward Android Keystore / hardware-backed trust;
2. add a first-class in-app permission/grant UX without weakening exact scope checks;
3. connect an LLM-backed planner behind the existing Registry → Permission → Verify boundary;
4. wire the checkpoint ritual into the founder workflow (periodic snapshot + external anchoring of the head hash, later hardware-anchored via Android Keystore);
5. move the task supervisor from Termux toward a native Android lifecycle/boot service while keeping Termux replaceable as a worker.
