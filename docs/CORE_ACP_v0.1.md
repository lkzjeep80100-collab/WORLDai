# CORE ACP v0.1 — Agent Client Protocol adapter

## Purpose

Expose CORE as an [ACP](https://agentclientprotocol.com) agent so any ACP
client — hermes.nvim, Zed, or future surfaces — can talk to the governed
CORE loop. This removes the dependency on a single interface, as required
by the canonical architecture.

The adapter follows the same principle as `core-bridge`: it is a thin,
unprivileged transport. All authority stays inside CORE.

## Transport

Newline-delimited JSON-RPC 2.0 over stdio, spawned by the client:

```bash
python3 core-acp/src/acp_agent.py --root /path/to/WORLDai --actor external:acp
```

No port is opened. The adapter binds nothing and listens only on stdin.

## Supported methods (v0.1)

| Method | Mapping to CORE |
|---|---|
| `initialize` | Static handshake: protocol version 1, no auth methods, `loadSession: false` |
| `session/new` | Registers an in-memory session (cwd recorded) |
| `session/prompt` | `BridgeService.message(text)` — the full `MESSAGE -> ROUTE -> PERMISSION -> TOOL -> VERIFY -> REMEMBER` cycle |
| `session/update` (notification, agent -> client) | `agent_message_chunk` with a rendered outcome summary |
| `authenticate` | No-op (CORE grants are signed founder-side, not client-side) |

Unsupported methods return JSON-RPC error `-32601`. Invalid prompts return
`-32602`.

## Rendering of outcomes

- `COMPLETED` — status, intent, tool, and the tool result payload.
- `PERMISSION_REQUIRED` — the client is told a **signed founder grant** is
  required; the adapter never approves anything by itself.
- `DENIED` — reported as an ACP refusal (`stopReason: "refusal"`).

`session/request_permission` (interactive client-side permission menus) is
deliberately deferred: the honest v0.1 answer reports the pause and routes
the founder to the signed-grant flow (`APPROVE_ONCE`). This preserves the
invariant that a menu click can never become an unsigned authorization.

## Hermes.nvim client configuration

```lua
require("hermes").setup({
  agents = {
    core = {
      command = "python3",
      args = { "/path/to/WORLDai/core-acp/src/acp_agent.py",
               "--root", "/path/to/WORLDai" },
      description = "CORE (WORLDai) governed agent",
    },
  },
})
-- then: hermes.connect("core")
```

## Security invariants

- The adapter holds no privilege: it calls `BridgeService` exactly like the
  loopback HTTP bridge does.
- Tool risk belongs to the registered `ToolDefinition`; the adapter cannot
  lower it or add arguments beyond what the tools accept.
- Every step remains audited (tool audit JSONL, runtime events, memory).
- No network listener; the only I/O is the client's own stdio.
