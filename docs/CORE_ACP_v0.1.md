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
deliberately deferred in v0.1: the honest v0.1 answer reports the pause and
routes the founder to the signed-grant flow (`APPROVE_ONCE`). This preserves
the invariant that a menu click can never become an unsigned authorization.
v0.2 makes the round trip available behind an explicit opt-in (below).

## v0.2 — interactive permission round trip (opt-in)

Launch the adapter with `--approvals` (or `CORE_ACP_APPROVALS=1`):

```bash
python3 core-acp/src/acp_agent.py --root /path/to/WORLDai \
  --actor external:acp --approvals
```

When a prompt returns `PERMISSION_REQUIRED` and approvals are enabled:

1. The adapter sends `session/request_permission` with two options,
   `allow_once` and `reject_once`, and the pending `toolCallId`.
2. The client's selection is still only a *choice relay*. On
   `allow_once`, `core-acp/src/approval.py` (`FounderApproval`) mirrors the
   exact guard rails of the task runtime's `APPROVE_ONCE` transport:
   risk levels 2-3 only, irreversible actions always refused, material
   fields restricted to the same allow-list, and a **signed**
   `Authorization` with `granted_by="founder-acp-approval"` and a
   15-minute expiry installed through the permission engine's signed
   authorization store.
3. CORE re-evaluates the original message once; the installed grant makes
   the second evaluation `ALLOW` if and only if the scope matches exactly.
4. `reject_once`, a cancelled outcome, or a failed grant are reported as
   honest refusals (`stopReason: "refusal"`); the tool never executes.

Trust model: this replicates the documented
`founder-chat-approval` prototype — the signing key is local, so a menu
click is treated as a founder approval exactly like the chat transport
already does. Without the flag, v0.1 behavior is preserved and no round
trip ever happens.

## Hermes.nvim client configuration

Minimal declaration only:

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

## Neovim client glue

`tools/setup_hermes_nvim.sh` automates the wiring: run it once from the
repository and it writes a lazy.nvim spec (`lua/plugins/worldai-core.lua`)
that installs [hermes.nvim](https://github.com/Ruddickmg/hermes.nvim) and
loads the glue with absolute paths. Non-lazy setups get the equivalent
snippet printed instead.

`core-acp/clients/hermes.lua` is a sample glue layer that turns hermes
notifications into a chat buffer and maps the `PermissionRequest` event to a
`vim.ui.select` menu. The selected option is relayed with
`hermes.respond(requestId, optionId)` — it is a *choice relay*, not an
authorization: risk > 0 actions still require a signed founder grant inside
CORE.

```lua
local glue = dofile("/path/to/WORLDai/core-acp/clients/hermes.lua")
glue.setup({ root = "/path/to/WORLDai" })

-- :CoreOpen        open the CORE chat buffer
-- :CoreConnect      connect to the CORE ACP agent
-- :CorePrompt <msg> create a session if needed, then send the message
```

- The adapter holds no privilege: it calls `BridgeService` exactly like the
  loopback HTTP bridge does.
- Tool risk belongs to the registered `ToolDefinition`; the adapter cannot
  lower it or add arguments beyond what the tools accept.
- Every step remains audited (tool audit JSONL, runtime events, memory).
- No network listener; the only I/O is the client's own stdio.
