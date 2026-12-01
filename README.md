# WORLDai — CORE

CORE is a local autonomous software entity designed to run on-device
(Android/Termux first), built around one principle: **security is the
structure, not a layer**.

## What CORE is

An agent with a preserved canonical identity, persistent memory, a signed
permission engine (risk levels 0-4) and an explicit lifecycle:

`SLEEP → LISTEN → THINK → PLAN → ASK → ACT → VERIFY → REMEMBER`

It never invents unsupported actions and never executes a sensitive tool
without a valid signed authorization.

## Repository map

| Path | Organ | Role |
|---|---|---|
| `core-identity/` | Identity | Canonical preservation snapshot + integrity verification |
| `core-memory/` | Memory | Structured records, SQLite persistence, supersession history |
| `core-runtime/` | Runtime | Lifecycle, event bus, durable task journal |
| `core-permissions/` | Permissions | Risk levels, signed grants, revocation, audit |
| `core-tools/` | Tools | Registry, permission gate, executors (incl. PayPal) |
| `core-router/` | Brain Router | Deterministic routing, adaptive observation |
| `core-orchestrator/` | Orchestration | Multi-step goal → plan → verify → synthesize |
| `core-bridge/` | Bridge | Authenticated loopback HTTP transport |
| `core-android/` | Android | Termux daemon, AccessibilityService UI bridge |
| `docs/` | Documentation | Implementation state + `docs/canonical-spec/` source archive |

## Identity integrity

The identity snapshot lives in `core-identity/canonical/`. The source archive
it points to lives in `docs/canonical-spec/`. The manifest references both.
Verify at any time:

```bash
python3 core-identity/verify.py
```

- `PRESENT` → identity intact.
- `TAMPERED` → a canonical file changed since the recorded baseline.
- Baseline regeneration is a deliberate founder action, never a runtime one:

```bash
python3 core-identity/verify.py --update-baseline
```

**Known limit (documented by design):** the baseline detects accidental
corruption. An attacker who can rewrite the files can rewrite the baseline.
A hardware-backed root of trust (Android Keystore) is the planned evolution.

## Tests

Each organ ships its own suite:

```bash
bash core-memory/run_tests.sh
bash core-runtime/run_tests.sh
bash core-permissions/run_tests.sh
bash core-tools/run_tests.sh
bash core-router/run_tests.sh
bash core-orchestrator/run_tests.sh
bash core-bridge/run_tests.sh
bash core-acp/run_tests.sh
bash core-identity/run_tests.sh
```

## For new collaborators (human or AI)

Read [`AGENTS.md`](AGENTS.md) first — it defines the crew, the working rules,
and the current mission board. Then:

1. Read `docs/canonical-spec/00_README_FIRST.md` first — it defines what CORE
   is and what must never change.
2. Read `docs/CORE_STATE.md` — current implementation state.
3. Never modify canonical files without founder approval; canonical changes
   require a documented baseline regeneration in the same commit.
4. Money flows (PayPal) stay founder-approved: no autonomous financial
   decision by CORE. Discussion history lives in the pull requests.

## Money-flow environment variables

PayPal tools read their configuration from the environment; nothing sensitive
is hard-coded:

| Variable | Required for | Effect when missing |
|---|---|---|
| `CORE_PAYPAL_ACCOUNT` | receive/send tools | PayPal account empty; webhook payee verification fails closed |
| `CORE_PAYPAL_MAX_PAYOUT` | `finance.paypal.send.payout` | any real payout is refused |
| `CORE_PAYPAL_RECEIPT_HMAC_KEY` | receipt integrity (recommended) | persisted receipts stay unsigned; with the key set, unsigned or tampered receipts are refused on read |
