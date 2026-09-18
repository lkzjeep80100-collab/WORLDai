# CORE Bridge v0.1

CORE Bridge is a transport adapter between CORE's local runtime and an authenticated external agent. It does not replace CORE, bypass the Tool Registry, or grant an external model founder authority.

## Security boundary

- Default bind is loopback only: `127.0.0.1:8765`.
- The server refuses a non-loopback bind in v0.1.
- A 256-bit random bearer token is created in `core-bridge/state/bridge.token`, stored with private file permissions when supported, and ignored by Git.
- The token value is never printed by the server and must not be committed, pasted into prompts, or shared in screenshots.
- The authenticated bridge identity defaults to `external:chatgpt`; it is distinct from `CORE` and `founder`.
- Direct RPC may invoke only registered Level 0/1 tools. The bridge cannot lower a tool's risk and refuses Level 2+ direct calls before execution.
- Accepted calls still traverse Tool Registry → Permission Engine → Executor → Verification → Audit → Memory.
- The default registry adds `directory.create` and hash-guarded `file.write` as Level 1 tools. Writes are project-root confined, canonical/security state paths are blocked, existing files require an exact SHA-256 precondition, and a local backup is created before replacement.
- No shell, payment, publication, destructive, credential-reading or arbitrary network tool is added by this bridge.

## Endpoints

Authenticated JSON endpoints:

- `GET /v1/health` — bridge/runtime status.
- `GET /v1/tools` — registered tool metadata and whether direct bridge RPC is allowed.
- `POST /v1/message` with `{ "message": "..." }` — enters the normal CORE orchestration loop as the configured external actor.
- `POST /v1/tool` with `{ "tool": "project.status", "arguments": {} }` — direct low-risk registered-tool RPC through the normal permission/execution path. This includes controlled `file.read`, `file.write` and `directory.create`; it does not include arbitrary shell execution.

## Start locally

```bash
python core-bridge/bridge.py
```

In a second Termux session:

```bash
python core-bridge/client.py health
python core-bridge/client.py tools
python core-bridge/client.py message "Donne-moi l’état du projet WORLDai"
python core-bridge/client.py tool project.status '{}'
```

The included client reads the token locally. Do not print or paste the token into ChatGPT.

## What this does not yet solve

A loopback HTTP server is deliberately not reachable from this ChatGPT session across the public Internet. v0.1 establishes the authenticated protocol and CORE-side trust boundary first. A later transport can connect this bridge through an explicitly paired secure channel, a user-controlled tunnel, or a native Android/connector transport without changing CORE's permission model.

That remote transport must add TLS/end-to-end transport security, pairing/revocation, replay protection and an explicit external-agent authorization policy before Internet exposure.
