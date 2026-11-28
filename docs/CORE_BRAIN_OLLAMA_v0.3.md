# CORE Brain Ollama v0.3 — Model-backed routing design

## What this adds

`core-router/src/llm_router.py` introduces `OllamaBrain`: an optional,
model-backed routing layer that plugs into the deterministic `BrainRouter`
without weakening any CORE invariant.

```
MESSAGE → BrainRouter (deterministic, unchanged)
              │ match → RoutePlan (as before)
              │ UNSUPPORTED
              ▼
          OllamaBrain.propose (local model, e.g. Ollama on Termux)
              │ valid intent + registered tool → RoutePlan proposal
              │ anything else → None (honest UNSUPPORTED)
              ▼
          PLAN → PERMISSION ENGINE → TOOL → VERIFY → REMEMBER  (unchanged)
```

## Security invariants (hard boundaries, tested)

1. **No invented actions.** The model can only return a known `RouteIntent`
   bound to a tool currently registered in the `ToolRegistry`. Unknown intent,
   unknown tool, malformed JSON or empty answer → `plan=None`.
2. **No permission bypass.** A model proposal is a `RoutePlan` like any other:
   it flows through the same permission engine, audit and verification steps.
   The model never sees credentials and never executes anything.
3. **Local-only.** The model is called on loopback (`http://127.0.0.1:11434` by
   default). No external API, no data leaving the device.
4. **Graceful degradation.** Model down, slow or stupid → the deterministic
   router's answer stands. CORE keeps working without a brain upgrade.

## Configuration (founder-side, environment variables)

| Variable | Default | Role |
|---|---|---|
| `CORE_OLLAMA_URL` | `http://127.0.0.1:11434` | Ollama endpoint (loopback) |
| `CORE_OLLAMA_MODEL` | `llama3.2` | Model tag to route with |

## Wiring it into the loop (integrator notes)

```python
from llm_router import OllamaBrain
from router import BrainRouter

brain = OllamaBrain(registry)          # registry = same ToolRegistry
proposal = brain.route(
    user_message,
    memory_context=memory_records,
    deterministic=BrainRouter(registry),
)
plan = proposal.plan or deterministic_unsupported_plan
```

The runtime keeps treating `plan.tool_name is None` as "no route" — the model
can only sharpen routing, never expand it.

## Testing without Ollama

`core-router/tests/test_llm_router.py` injects a fake `complete` function:
deterministic-first priority, accepted proposals, unknown-intent rejection,
unknown-tool rejection, explicit UNSUPPORTED, garbage/empty answers and
non-dict arguments are all covered. No network is touched.

## Install Ollama for real (founder)

- On Omarchy/PC: `sudo pacman -S ollama`, then `ollama pull llama3.2`.
- On Termux: Ollama is not officially packaged; run it on the PC and set
  `CORE_OLLAMA_URL` to the PC's LAN address reachable from the phone, or wait
  for a llama.cpp/Termux binding. Never expose the Ollama port beyond LAN.
