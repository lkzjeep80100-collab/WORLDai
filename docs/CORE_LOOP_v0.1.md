# CORE End-to-End Loop v0.1

**Status:** implemented and tested 2026-09-18

This is operational documentation. It does not alter CORE's canonical identity.

## First complete local cycle

The first executable cycle is:

`MESSAGE → MEMORY CONTEXT → THINK → BRAIN ROUTER → PLAN → PERMISSION → TOOL → VERIFY → REMEMBER → LISTEN`

A concrete supported message is:

```text
Donne-moi l’état du projet WORLDai
```

Brain Router v0.1 deterministically maps that intent to the registered Level 0 tool `project.status`. The tool's risk remains owned by the Tool Registry, the Permission Engine evaluates the action, the tool executes, the result is verified, and the verified result is persisted to CORE Memory before the runtime returns to `LISTEN`.

## Run it on the phone

From the repository root:

```bash
python core-orchestrator/cli.py "Donne-moi l’état du projet WORLDai"
```

The command writes live runtime data only to ignored paths:

- `core-memory/data/core-live.db`
- `core-tools/data/audit.jsonl`
- `core-permissions/data/authorizations.jsonl` when grants are installed
- `core-permissions/state/founder.authority.key`

No secret or live state is intended to be committed to Git.

## Runtime events

The completed cycle exposes the following relevant events in order:

1. `MESSAGE`
2. `ROUTE_SELECTED`
3. `TOOL_REQUESTED`
4. `TOOL_ALLOWED`
5. `TOOL_COMPLETED`
6. `MEMORY_RECORDED`
7. `CYCLE_COMPLETED`

State transitions around tool execution remain governed by the existing lifecycle:

`LISTEN → THINK → PLAN → ACT → VERIFY → REMEMBER → LISTEN`

For a higher-risk tool without an existing authorization, execution stops in `ASK` instead of bypassing the permission boundary.

## Brain Router v0.1 scope

The first router is intentionally deterministic and narrow. It proves the routing contract without putting an LLM in control of tool permissions.

Supported intent:

- current WORLDai project status → `project.status`

Unsupported messages return `UNSUPPORTED` and safely return the runtime to `LISTEN`; the router does not invent a tool call.

Future model-backed routing may replace the intent detector, but it must still produce plans against registered tools and cannot define tool risk or authorization scope.

## Memory behavior

Before routing, the loop reads current memory records as context. After successful verification, the tool result is written as a `RESULTS / operational` memory record with:

- original message
- route id and intent
- tool name
- execution status
- verified output
- verification detail
- permission decision and basis

Failed tool executions that reach the remember phase are written to `FAILURES` instead.

## Tested invariants

Automated tests verify that:

- memory is consulted before routing;
- the message is routed to a registered tool;
- the permission engine is traversed;
- the tool result is verified;
- the verified result is persisted;
- the result survives SQLite close/reopen;
- runtime returns to `LISTEN` after a completed cycle;
- unsupported intent does not cause an invented action;
- event ordering reflects the real execution path.

## Important remaining limits

This is the first real local loop, not full autonomous CORE.

- Router v0.1 has one deterministic supported intent.
- There is no model-backed reasoning provider yet.
- A permission-required cycle can pause in `ASK`, but the conversational grant/resume UX is not yet implemented in the orchestrator.
- `identity_authorized=True` in Memory remains a temporary guard for identity-critical writes.
- Local founder signing material is still file-backed until Android Keystore integration.
- Android-native events, notifications, sensors, voice and app functions are not connected yet.
